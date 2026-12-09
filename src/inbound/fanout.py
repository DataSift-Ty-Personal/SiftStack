"""The keyword map: every seller search worth having in the service area, its local volume (or "no data"), its
intent, the page type it needs, its cluster (a seller situation), one main keyword per page, the page that already
targets it (or "missing"), and a priority. It decides which pages get built.

The steps, each one free unless a paid client is handed in:
  1. Seeds: inbound/keywords.universe and the seed phrases themselves (the core seller phrases and each seller
     avatar's searches, place-free), the profile's own keywords, and the searches Search Console already shows the
     site for. Autocomplete for each cluster's head term, and People Also Ask questions and related searches from
     one organic search per head term (DataForSEO, else SerpApi's google_autocomplete and google engines). With
     DataForSEO on, Labs keyword ideas and related keywords add national searches (labelled "country"); an idea
     that names words or places the business never uses is left out. Every search keywords.negative_hit or
     keywords.trademark_hit catches is dropped (realtors, rentals, jobs, buying a house, other brands).
  2. Volume: DataForSEO search volume in ONE task at the profile's first county, then one task at the main city for
     what the county left blank; else Google Ads Keyword Planner (inbound/gads, the calls keyword_plan makes);
     else Search Console impressions (scope "gsc"); else None ("no data"), never 0. A "near me" search keeps its
     number for reading but is never a page's main keyword.
  3. Intent and page type by rules: a place plus a core seller phrase is local and an area page (the home city's
     searches belong to the home page, never an area page of their own); a seller situation is a situation page;
     a question is a post (its variants are one post's FAQ, never a page each); the business's own name is
     navigational; a core seller phrase with no place is the service (home) page.
  4. One main keyword per page: inside a page group (a cluster and a page type, plus the place for an area page and
     the question for a post), intent first (local beats general), then the home place, then volume.
  5. The pages that already target it: the business's own site (a title or H1 holding the keyword, on an address
     that fits the page type) and Search Console's page and query rows. Status: have, weak (ranks past 10, or the
     title lacks the keyword), missing, conflict (two pages target it: the Search Console cleanup resolves it), skip.
  6. The four-test rule for a missing page: demand (10 or more searches at the county or city, or Search Console
     impressions), results that show pages dedicated to the topic (3 or more of the top 10, one organic search,
     capped by max_serp_checks), the business offers it, and the page would be at least 50% different from its
     siblings (pagecheck's shingles, through content.page_draft's doorway check). A failed test is "skip" with the
     reason; a test that could not run is said, never counted as a pass or a fail.
  7. Priority = volume x intent value (local 1.0, situation 0.9, service 0.8, question 0.5, navigational 0) x
     (100 minus difficulty) / 100, difficulty from DataForSEO (national); without one the priority is None, sorted
     after numbered rows, never treated as zero.

Saved in the inbound history as the kv entry "keyword_map" (plus a dated snapshot of its counts). Portable:
standard library plus `from . import ...`; dataforseo, serp, gsc, siteaudit, pagecheck, gads and history are
imported inside the functions that need them.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
from datetime import date, datetime, timezone
from urllib.parse import urlparse

from . import avatars, content, keywords, textrules

KV_KEY = "keyword_map"
MAX_KEYWORDS = 1000             # one search volume task holds 1,000 searches
MAX_AUTOCOMPLETE = 8            # autocomplete reads a run (one per cluster head term)
HEAD_SEARCHES = 8               # organic searches a run for People Also Ask (one per cluster head term)
MAX_SERP_CHECKS = 10            # organic searches a run for the four-test results check
MAX_PAGES = 60
MIN_DEMAND = 10
DEDICATED_MIN = 3
SERPAPI_USD = 0.01
COUNTY_AVATARS = ("inherited", "coowned", "deadline")
INTENT_VALUE = {"local": 1.0, "situation": 0.9, "question": 0.5, "navigational": 0.0}
SERVICE_VALUE = 0.8             # a core seller phrase with no place: the service (home) page
INTENT_RANK = {"local": 0, "situation": 1, "question": 2, "unknown": 3, "navigational": 4}
STATUS_ORDER = ("missing", "weak", "conflict", "have", "skip")
QUESTION_RX = re.compile(r"^(how|what|whats|can|do|does|did|should|is|are|why|when|where|who|which|will|would|could|"
                         r"may|must)\b")
NEAR_ME = re.compile(r"\bnear me\b|\bnearby\b|\bclose to me\b|\baround me\b")
NOT_OFFERED = re.compile(r"\b(land|lots?|acres?|acreage|mobile homes?|manufactured homes?|commercial|apartment "
                         r"(?:building|complex)|cars?|trucks?|businesses|timeshares?)\b")
DIRECTORIES = ("yelp.", "bbb.org", "angi.", "angieslist.", "homeadvisor.", "thumbtack.", "facebook.", "linkedin.",
               "zillow.", "realtor.com", "redfin.", "trulia.", "nextdoor.", "yellowpages.", "mapquest.", "manta.",
               "chamberofcommerce.", "houzz.", "porch.", "reddit.", "quora.", "youtube.", "instagram.", "tiktok.",
               "twitter.", "craigslist.", "expertise.com", "birdeye.", "trustpilot.", "superpages.", "local.com",
               "citysearch.", "foursquare.", "bizapedia.", "opencorporates.", "dandb.", "buzzfile.", "wikipedia.",
               "google.com", "apple.com", "bing.com", "homelight.", "opendoor.", "offerpad.", "fastexpert.")
STOP = {"a", "an", "the", "of", "in", "to", "and", "or", "for", "with", "my", "your", "our", "i", "we", "me", "you",
        "is", "are", "do", "does", "did", "can", "how", "what", "whats", "when", "where", "who", "why", "which",
        "should", "will", "would", "could", "it", "its", "on", "at", "by", "from", "as", "be", "if", "that", "this",
        "near", "nearby", "there", "they", "them", "their", "us", "am", "was", "were", "has", "have", "had", "get",
        "much", "many", "much", "some", "any", "one", "out", "up", "so", "than", "into", "about"}
GENERIC = {"sell", "house", "home", "property", "cash", "fast", "buy", "buyer", "company", "offer", "quick",
           "quickly", "sale", "selling"}
VOCAB_EXTRA = {"fast", "quick", "quickly", "cash", "offer", "company", "companies", "buyer", "buyers", "investor",
               "investors", "near", "me", "nearby", "local", "legit", "reviews", "review", "scam", "best", "top", "how",
               "what", "much", "worth", "value", "price", "get", "pay", "paid", "without", "agent", "realtor", "as",
               "is", "condition", "old", "need", "needs", "repair", "repairs", "help", "sale", "owner", "long", "take",
               "takes", "money", "close", "closing", "day", "days", "week", "weeks", "month", "months", "house", "home",
               "property", "sell", "selling", "sold", "buy", "buys", "tax", "taxes", "lien", "liens", "mortgage", "owe",
               "behind", "after", "before", "during", "while", "family", "parent", "parents", "estate", "probate",
               "inherited", "inherit", "inheritance", "tenant", "tenants", "rental", "landlord", "divorce", "vacant",
               "empty", "relocating", "moving", "foreclosure", "can", "do", "does", "should", "will", "who", "why",
               "when", "where", "which", "my", "your", "a", "an", "the", "to", "in", "for", "with", "of", "and", "or",
               "i", "it", "we", "us", "our", "you", "they", "if", "on", "by", "at", "from", "fees", "commission",
               "costs", "cost", "pros", "cons", "vs", "versus", "or", "process", "work", "works", "legal", "lawyer",
               "attorney", "court", "deed", "title", "equity", "process", "steps", "step", "tips", "guide"}
# Which existing page holds which search (page first). A title says a search word for word when its words come in
# the same order with only these filler words between them: "Sell an Inherited House in Knoxville, TN" says "sell
# inherited house knoxville". "as", "is", "how" and "with" are never filler ("sell house as is").
FILLER = frozenset({"a", "an", "the", "in", "of", "on", "to", "for", "at", "your", "my", "our", "and"})
# A seller says house, home or property for the same thing (live 2026-12-08: "Sell a Vacant Property" read as not
# holding "sell vacant house" and the vacant-house group went looking for a page that already existed).
SAME_WORD = {"home": "house", "property": "house", "propertie": "house"}
POST_RX = re.compile(r"/(blog|news|articles?|posts?|guides?|resources?|learn|insights|library)/[^/]+|/(19|20)\d{2}/\d{1,2}/")
# Words a situation page's address carries, read in the path itself: "/sell-house-as-is/" is the needs-work page
# although "as is" is two filler words, and "/tired-landlord/" the rental page.
SITUATION_URL = {
    "inherited": ("inherit", "probate", "estate", "executor", "heir"),
    "repairs": ("as-is", "asis", "repair", "fixer", "condition", "damage", "code-violation", "foundation", "hoarder",
                "needs-work"),
    "landlord": ("landlord", "rental", "tenant"),
    "vacant": ("vacant", "empty", "abandon"),
    "moving": ("relocat", "moving", "downsiz", "out-of-state"),
    "coowned": ("divorce", "co-own", "joint", "sibling", "partition"),
    "deadline": ("foreclos", "tax", "lien", "behind", "auction", "bankrupt"),
}


# ---------------------------------------------------------------------- words
def _norm(text) -> str:
    t = textrules.strip_dashes(str(text or "")).lower().replace("'", "")
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split())


def _stem(w: str) -> str:
    if len(w) > 5 and w.endswith("ing"):
        return w[:-3]
    if len(w) > 5 and w.endswith("ed"):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _tokens(text) -> list[str]:
    return [_stem(w) for w in _norm(text).split()]


def _content(text, places: list[str] | None = None) -> set[str]:
    low = _norm(text)
    for pl in places or []:
        low = re.sub(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(_norm(pl)), " ", low)
    return {_stem(w) for w in low.split() if w not in STOP and len(w) > 1}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / float(len(a | b)) if (a or b) else 0.0


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _domain(url: str) -> str:
    try:
        return urlparse(url if "://" in url else "https://" + url).netloc.lower().removeprefix("www.")
    except ValueError:
        return ""


def _path(url: str) -> str:
    try:
        return urlparse(url).path or "/"
    except ValueError:
        return "/"


def is_directory(url_or_domain: str) -> bool:
    d = _domain(url_or_domain) if "/" in str(url_or_domain or "") or "." in str(url_or_domain or "") else ""
    d = d or str(url_or_domain or "").lower()
    return any(x in d for x in DIRECTORIES)


# ---------------------------------------------------------------------- the profile's places and words
def _area(profile: dict) -> dict:
    pl = content.places_of(profile or {})
    names = sorted({x for x in pl["cities"] + pl["counties"] + pl["neighborhoods"] if x}, key=len, reverse=True)
    return dict(pl, names=names, base=pl["base_city"], home={pl["base_city"].lower()} if pl["base_city"] else set(),
                brand=_norm(((profile or {}).get("business") or {}).get("name")))


def _unbranded(text, area: dict | None = None) -> str:
    """A heading without the business's own name: "... | <the business>" says nothing about a search (live
    2026-12-08: a business named "... Home Buyers" gave every title "home" and "buyers", so three Knox County posts
    held "house buyers knox county" and read as fighting over it)."""
    t = _norm(text)
    b = (area or {}).get("brand") or ""
    if len(b) >= 4:
        t = re.sub(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(b), " ", t)
    return " ".join(t.split())


def _brand(profile: dict) -> tuple[str, set[str]]:
    b = (profile or {}).get("business") or {}
    name = _norm(b.get("name"))
    own = {w for w in name.split() if w not in GENERIC | STOP | {"homes", "houses", "buyers", "properties",
                                                                   "investments", "investors", "group", "llc", "inc",
                                                                   "co", "solutions", "real", "estate", "tn"}}
    stem = _domain(str(b.get("site") or "")).split(".")[0] if b.get("site") else ""
    if stem and stem not in GENERIC and len(stem) > 3:
        own.add(stem)
    return name, own


def place_of(keyword: str, profile: dict) -> str:
    """The service-area place a search names, as a title writes it ('' when none)."""
    return content.find_place(keyword, profile or {})


def classify(keyword: str, profile: dict) -> dict:
    """{"intent", "page_type", "cluster", "place", "near_me"} by rules (no model)."""
    low = _norm(keyword)
    area = _area(profile)
    place = place_of(low, profile)
    near = bool(NEAR_ME.search(low))
    name, own = _brand(profile)
    words = set(low.split())
    if (name and name in low) or (own and own <= words):
        return {"intent": "navigational", "page_type": "skip", "cluster": avatars.GENERAL, "place": place,
                "near_me": near}
    aid = avatars.avatar_of_words(low) or ""
    core = _strip_place(low, area) in {_norm(x) for x in keywords.CORE}
    if (QUESTION_RX.match(low) or str(keyword or "").strip().endswith("?")) and not core:
        return {"intent": "question", "page_type": "post", "cluster": aid or avatars.GENERAL, "place": place,
                "near_me": near}
    if aid:
        return {"intent": "local" if (place or near) else "situation", "page_type": "situation", "cluster": aid,
                "place": place, "near_me": near}
    if near:
        return {"intent": "local", "page_type": "service", "cluster": avatars.GENERAL, "place": place, "near_me": True}
    if place:
        home = place.lower() in area["home"]
        return {"intent": "local", "page_type": "service" if home else "area", "cluster": avatars.GENERAL,
                "place": place, "near_me": False}
    return {"intent": "unknown", "page_type": "service", "cluster": avatars.GENERAL, "place": "", "near_me": False}


def intent_value(row: dict) -> float:
    if row.get("intent") in INTENT_VALUE:
        return INTENT_VALUE[row["intent"]]
    return SERVICE_VALUE if row.get("page_type") == "service" else 0.5


def priority(row: dict) -> float | None:
    """volume x intent value x (100 - difficulty) / 100; None when the volume or the difficulty is unknown."""
    v, d = row.get("volume"), row.get("difficulty")
    if v is None or d is None:
        return None
    return round(float(v) * intent_value(row) * (100.0 - float(d)) / 100.0, 2)


def _sort_key(row: dict, fill: float | None = None):
    """Best first. A search whose difficulty is unknown is ordered as if it had the median difficulty of the
    searches that have one (fill); its shown priority stays 'no data'. Difficulty is national and most local
    searches have none, so a town that shares its name with a bigger city carried that city's number and went
    ahead of every town without one (live 2026-12-08: 'we buy houses louisville', 10 searches a month on Louisville,
    Kentucky's difficulty, was planned ahead of 'we buy houses maryville' at 20, and the doorway check then skipped
    Maryville as too close to it)."""
    p, v = row.get("priority"), row.get("volume")
    if p is None and v is not None and fill is not None:
        p = priority(dict(row, difficulty=fill))
    return (p is None, -(p or 0.0), v is None, -(v or 0), not row.get("main"), row.get("rank", 999),
            row.get("keyword") or "")


def _median_difficulty(rows: list[dict]) -> float | None:
    known = sorted(float(r["difficulty"]) for r in rows if r.get("difficulty") is not None)
    if not known:
        return None
    mid = len(known) // 2
    return known[mid] if len(known) % 2 else (known[mid - 1] + known[mid]) / 2.0


def _ranks(profile: dict, area: dict):
    """(phrase rank, place rank) for a search: where its phrase sits in the profile's own core list, then the
    standard lists, and where its place sits in the service area's own order. They break ties when there is no
    volume, so a no-data map follows the owner's order rather than the alphabet."""
    order: list[str] = []
    for x in list((((profile or {}).get("keywords") or {}).get("core")) or []) + list(keywords.CORE) + \
            list(keywords.SPEED) + list(keywords.AS_IS) + list(keywords.NO_AGENT) + list(keywords.VALUATION):
        n = _norm(x)
        if n and n not in order:
            order.append(n)
    places = [n.lower() for n in [area["base"]] + area["cities"] + area["counties"] + area["neighborhoods"] if n]

    def phrase_rank(kw: str) -> int:
        core = _strip_place(kw, area)
        return order.index(core) if core in order else len(order)

    def place_rank(place: str) -> int:
        pl = (place or "").lower()
        return places.index(pl) if pl in places else len(places)
    return phrase_rank, place_rank


# ---------------------------------------------------------------------- seeds
def _seed_phrases(profile: dict) -> list[str]:
    out: list[str] = []
    kw = (profile or {}).get("keywords") or {}
    for group in keywords.INTENT_GROUPS.values():
        out += list(group)
    for seeds in keywords.situation_seeds().values():
        out += list(seeds["phrase"]) + list(seeds["exact"])
    out += [str(x) for x in (kw.get("core") or []) + (kw.get("situations") or []) + (kw.get("extra") or [])]
    seen, uniq = set(), []
    for x in out:
        n = _norm(x)
        if n and n not in seen:
            seen.add(n)
            uniq.append(n)
    return uniq


def heads(profile: dict) -> list[tuple[str, str]]:
    """(cluster, head term) for each cluster: the general cluster's first core phrase, then each avatar's first
    seed, with the home city (a county for the court avatars)."""
    area = _area(profile)
    core = [_norm(x) for x in (((profile or {}).get("keywords") or {}).get("core") or keywords.CORE) if _norm(x)]
    city = (area["base"] or (area["cities"][0] if area["cities"] else "")).lower()
    county = (area["counties"][0] if area["counties"] else "").lower()
    out = [(avatars.GENERAL, ("%s %s" % (core[0] if core else keywords.CORE[0], city)).strip())]
    for aid in avatars.ORDER:
        seed = (avatars.get(aid)["google"].get("phrase") or [""])[0]
        where = county if (aid in COUNTY_AVATARS and county) else city
        if seed:
            out.append((aid, ("%s %s" % (seed, where)).strip()))
    return out


def _vocab(profile: dict, seeds: list[str]) -> set[str]:
    words = set(VOCAB_EXTRA)
    for s in seeds:
        words |= set(_norm(s).split())
    for n in _area(profile)["names"]:
        words |= set(_norm(n).split())
    st = (_area(profile)["state"] or "").lower()
    if st:
        words.add(st)
    words |= {_stem(w) for w in list(words)}
    return words


def _strip_place(keyword: str, area: dict) -> str:
    """The search without its service-area place ('sell inherited house knox county' to 'sell inherited house')."""
    low = _norm(keyword)
    for n in area.get("names") or []:
        low = re.sub(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(_norm(n)), " ", low)
    return " ".join(low.split())


def _fits_vocab(keyword: str, vocab: set[str]) -> bool:
    return all((w in vocab or _stem(w) in vocab) for w in _norm(keyword).split())


def _seller_words(text: str) -> bool:
    return bool(re.search(r"\b(sell|selling|sold|house|houses|home|homes|property|cash|buyer|buyers|probate|"
                          r"inherit\w*|estate|tenant\w*|landlord|foreclos\w*|offer|realtor|agent|closing)\b", _norm(text)))


class _Found:
    """The searches gathered so far: keyword -> {sources, tier, impressions, ...}."""

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.dropped = {"negative": 0, "trademark": 0, "vocab": 0, "folded": 0}

    def add(self, keyword: str, source: str, tier: int, **extra) -> bool:
        kw = _norm(keyword)
        if not kw or len(kw) > 80 or len(kw.split()) > 12:
            return False
        if keywords.negative_hit(kw):
            self.dropped["negative"] += 1
            return False
        if keywords.trademark_hit(kw):
            self.dropped["trademark"] += 1
            return False
        r = self.rows.get(kw)
        if r is None:
            r = self.rows[kw] = {"keyword": kw, "sources": [], "tier": tier}
        if source not in r["sources"]:
            r["sources"].append(source)
        r["tier"] = min(r["tier"], tier)
        for k, v in extra.items():
            if v is not None and r.get(k) is None:
                r[k] = v
        return True


# ---------------------------------------------------------------------- the paid and free readers
class _Reader:
    """Organic results and autocomplete through DataForSEO, else SerpApi; each answer kept for the run. A budget
    refusal or a stopping error ends that source for the rest of the run and is said once."""

    def __init__(self, client, serp, location_code, serp_location, notes, *, cache_only: bool = False):
        self.client, self.serp = client, serp
        self.loc, self.serp_loc = location_code, serp_location
        self.notes = notes
        self.cache: dict[str, dict | None] = {}
        self.ac_cache: dict[str, list] = {}
        self.dead: set[str] = set()
        self.organic_calls = 0
        self.cache_only = cache_only     # a dry box: a refused search is counted, cached answers still read
        self.refused = 0

    def _fail(self, source: str, exc: Exception) -> None:
        from . import dataforseo
        from . import serp as serp_mod
        if self.cache_only and isinstance(exc, serp_mod.SearchBudget):
            self.refused += 1
            return
        stop = isinstance(exc, (dataforseo.Budget, serp_mod.SearchBudget)) or bool(getattr(exc, "stop", False))
        if source not in self.dead and stop:
            self.dead.add(source)
            self.notes.append("%s stopped this run: %s" % (source, str(exc)[:160]))
        elif not stop:
            self.notes.append("a %s read failed: %s" % (source, str(exc)[:160]))

    def has_source(self) -> bool:
        return (self.client is not None and "DataForSEO" not in self.dead) or \
            (self.serp is not None and self.serp.ready() and "SerpApi" not in self.dead)

    def organic(self, keyword: str, *, paa: bool = False, place: str = "") -> dict | None:
        key = _norm(keyword)
        if key in self.cache and (self.cache[key] is not None or not self.has_source()):
            return self.cache[key]
        out = None
        if self.client is not None and "DataForSEO" not in self.dead:
            try:
                out = self.client.organic(key, location_code=self.loc, paa_clicks=1 if paa else 0)
                self.organic_calls += 1
            except Exception as exc:  # noqa: BLE001
                self._fail("DataForSEO", exc)
        elif self.serp is not None and self.serp.ready() and "SerpApi" not in self.dead:
            try:
                raw = self.serp.google(key, location="" if place else (self.serp_loc or ""))
                self.organic_calls += 1
                out = {"organic": [{"rank": r.get("position"), "url": r.get("link") or "",
                                    "domain": _domain(r.get("link") or ""), "title": r.get("title") or "",
                                    "description": r.get("snippet") or ""}
                                   for r in raw.get("organic_results") or [] if isinstance(r, dict)],
                       "paa": [{"question": q.get("question") or ""} for q in raw.get("related_questions") or []
                               if isinstance(q, dict)],
                       "related": [s.get("query") or "" for s in raw.get("related_searches") or [] if isinstance(s, dict)]}
            except Exception as exc:  # noqa: BLE001
                self._fail("SerpApi", exc)
        self.cache[key] = out
        return out

    def autocomplete(self, keyword: str) -> list[str]:
        key = _norm(keyword)
        if key in self.ac_cache:
            return self.ac_cache[key]
        got: list[str] = []
        if self.client is not None and "DataForSEO" not in self.dead:
            try:
                got = list(self.client.autocomplete(key, location_code=self.loc) or [])
            except Exception as exc:  # noqa: BLE001
                self._fail("DataForSEO", exc)
        elif self.serp is not None and self.serp.ready() and "SerpApi" not in self.dead:
            try:
                raw = self.serp.search({"engine": "google_autocomplete", "q": key})
                got = [str(s.get("value") or "") for s in raw.get("suggestions") or [] if isinstance(s, dict)]
            except Exception as exc:  # noqa: BLE001
                self._fail("SerpApi", exc)
        self.ac_cache[key] = got
        return got


def _location(client, area: dict, notes: list[str]) -> tuple[int | None, int | None, str, str]:
    """(county code, city code, county name, city name) for DataForSEO; None where it could not be found."""
    state_name = area.get("state_name") or ""
    county = area["counties"][0] if area["counties"] else ""
    city = area["base"] or (area["cities"][0] if area["cities"] else "")
    cc = ci = None
    if client is None:
        return None, None, county, city
    try:
        if county and state_name:
            cc = client.location_code("%s,%s,United States" % (county, state_name))
        if city and state_name:
            ci = client.location_code("%s,%s,United States" % (city, state_name))
    except Exception as exc:  # noqa: BLE001
        notes.append("DataForSEO's location list could not be read (%s)" % str(exc)[:120])
    if county and cc is None:
        notes.append("DataForSEO has no location for %s, %s, so the county volume step was skipped" % (county, state_name))
    return cc, ci, county, city


def _county_codes(client, area: dict, notes: list[str]) -> list[tuple[int, str]]:
    """Every service-area county's DataForSEO location code, each with its name ([] without a client). A county
    DataForSEO has no code for is said in the notes and left out."""
    state_name = area.get("state_name") or ""
    out: list[tuple[int, str]] = []
    if client is None or not state_name:
        return out
    for county in dict.fromkeys(str(c) for c in (area.get("counties") or []) if str(c).strip()):
        try:
            code = client.location_code("%s,%s,United States" % (county, state_name))
        except Exception as exc:  # noqa: BLE001
            notes.append("DataForSEO's location list could not be read for %s (%s)" % (county, str(exc)[:80]))
            continue
        if code is None:
            notes.append("DataForSEO has no location for %s, %s, so its volume was not measured" % (county, state_name))
            continue
        out.append((int(code), county))
    return out


# ---------------------------------------------------------------------- Search Console and Keyword Planner
def _gsc_rows(profile: dict, google) -> tuple[list[dict] | None, str]:
    if google is None:
        return None, "Search Console was not read (no Google sign-in was given)"
    try:
        if not google.ready():
            return None, "Search Console is not connected for the inbound team"
    except Exception:  # noqa: BLE001
        return None, "Search Console is not connected for the inbound team"
    from . import gsc
    site = gsc.site_of(profile)
    if not site:
        return None, "there is no Search Console property set (INBOUND_GSC_SITE or business.gsc_site)"
    start, end = gsc.window(28)
    try:
        return gsc.query(google, site, start, end, dimensions=("query", "page"), row_limit=5000), ""
    except Exception as exc:  # noqa: BLE001
        return None, "Search Console could not be read (%s)" % str(exc)[:160]


def _planner(profile: dict, kws: list[str], ads, notes: list[str]) -> dict[str, int | None]:
    """Keyword Planner volumes for the searches it knows (the calls keyword_plan makes); {} when not connected."""
    try:
        from . import gads
    except ImportError:  # a folder without the Google Ads client (a skill)
        return {}
    try:
        client = ads if ads is not None else gads.client(profile)
        if not client.ready():
            return {}
    except Exception:  # noqa: BLE001
        return {}
    area = (profile or {}).get("service_area") or {}
    geo = []
    try:
        names = ["%s, %s" % (c, area.get("state", "")) for c in (area.get("cities") or [])[:5]]
        geo = [g["id"] for g in gads.geo_suggest(client, names) if g.get("id")] if names else []
    except Exception:  # noqa: BLE001
        geo = []
    try:
        ideas = gads.keyword_ideas(client, kws[:20], geo_ids=geo or (gads.US,))
    except Exception as exc:  # noqa: BLE001
        notes.append("Keyword Planner could not be read (%s)" % str(exc)[:160])
        return {}
    out: dict[str, int | None] = {}
    for i in ideas:
        n = int(i.get("avg_monthly_searches") or 0)
        out[_norm(i.get("keyword"))] = n if n > 0 else None
    notes.append("Keyword Planner volumes are for %s" % ("the service area's cities" if geo else "the whole country"))
    return out


# ---------------------------------------------------------------------- pages
def page_text(pg: dict) -> str:
    """A crawled page's words for the doorway check: its title, headings and body paragraphs (or its text)."""
    parts = [str(pg.get("title") or "")] + [str(x) for x in pg.get("h1") or []]
    parts += [str(x) for x in pg.get("h2") or []] + [str(x) for x in pg.get("h3") or []]
    parts += [str(x) for x in pg.get("paragraphs") or []]
    if pg.get("text"):
        parts.append(str(pg["text"]))
    return "\n".join(p for p in parts if p.strip())


def _slug_words(url: str) -> set[str]:
    return {_stem(w) for w in re.split(r"[^a-z0-9]+", _path(url).lower()) if w and not w.isdigit()}


def _url_fits(row: dict, url: str, area: dict) -> bool:
    path = _path(url).strip("/")
    depth = len([x for x in path.split("/") if x])
    words = _slug_words(url)
    pt = row["page_type"]
    if pt == "service":
        return depth <= 1
    if pt == "area":
        place = _norm(re.sub(r"\s+county$", "", row.get("place") or "", flags=re.I))
        return bool(place) and all(_stem(w) in words or w in words for w in place.split())
    kw = {w for w in _content(row["keyword"], area["names"]) if w not in GENERIC and len(w) >= 4}
    if pt == "situation":
        aid = row.get("cluster") or ""
        hint = {_stem(w) for w in _norm(avatars.name_of(aid)).split() if len(w) >= 4} if aid in avatars.ORDER else set()
        return bool(words & (kw | hint)) or any(s in path.lower() for s in SITUATION_URL.get(aid, ()))
    if pt == "post":
        return bool(kw) and (len(words & kw) >= max(1, int(math.ceil(len(kw) * 0.5))) or
                             ("blog" in words and bool(words & kw)))
    return False


def _same(words) -> set[str]:
    return {SAME_WORD.get(w, w) for w in words}


def _heading_holds(row: dict, pg: dict, area: dict) -> tuple[bool, bool]:
    """(the title or an H1 holds the keyword or its close form, the title says the keyword word for word)."""
    title = _unbranded(pg.get("title"), area)
    heads = " ".join([title] + [_unbranded(x, area) for x in pg.get("h1") or []])
    want = _same(_content(row["keyword"], area["names"]))
    have = _same(_tokens(heads))
    close = bool(want) and len(want & have) >= max(1, int(math.ceil(len(want) * 0.75)))
    if row.get("place"):
        pl = _norm(re.sub(r"\s+county$", "", row["place"], flags=re.I))
        close = close and pl in _norm(heads)
    return close, _in_order(row["keyword"], title)


def _seq(text) -> list[str]:
    return [_stem(w) for w in _norm(text).split() if w not in FILLER]


def _in_order(keyword: str, text: str) -> bool:
    """The text says the search word for word: its words in the same order, only filler words between them."""
    kw, tx = _seq(keyword), _seq(text)
    return bool(kw) and any(tx[i:i + len(kw)] == kw for i in range(len(tx) - len(kw) + 1))


def _is_post(url: str) -> bool:
    return bool(POST_RX.search(_path(url).lower()))


def titled(row: dict, pg: dict, area: dict | None = None) -> bool:
    """The page's title says the search word for word (the business's own name aside)."""
    return _in_order(row["keyword"], _unbranded(pg.get("title"), area))


def hold(row: dict, pg: dict, area: dict) -> int:
    """How an existing page holds a search: 2 its title or an H1 says it word for word, 1 a heading holds it in close
    form, 0 not at all; the address must fit the kind of page the search wants. The home page holds every service
    search (a local business's home page is its service page); another page holds a service search only word for
    word, since "sell house as is knoxville" in close form is "sell house knoxville", which half the site says."""
    url = str(pg.get("url") or "")
    heads = [_unbranded(pg.get("title"), area)] + [_unbranded(x, area) for x in pg.get("h1") or []]
    exact = any(_in_order(row["keyword"], h) for h in heads if h.strip())
    if row["page_type"] == "service":
        if not _path(url).strip("/"):
            return 2 if exact else 1
        return 2 if exact and not _is_post(url) and _url_fits(row, url, area) else 0
    if not _url_fits(row, url, area):
        return 0
    if exact:
        return 2
    return 1 if _heading_holds(row, pg, area)[0] else 0


def _prefer(page_type: str, urls) -> list[str]:
    """A post answers a question and a page answers a seller: when both kinds hold a search, keep the right kind
    (live 2026-12-08: a how-to post took the needs-work searches from the as-is page, and an inherited-house page
    and the how-to post on the same topic read as two pages fighting over one search)."""
    urls = list(urls)
    right = [u for u in urls if _is_post(u) == (page_type == "post")]
    return right or urls


def place_groups(by_group: dict[str, list[dict]], pages: list[dict], area: dict, main_key) -> dict[str, dict]:
    """Page first: which existing page answers each group of searches. {group: {"url", "hits", "home_page"}}, hits
    the pages holding the group's main search at the best level, the right kind kept. Groups change in place:

    1. A group goes to the page that holds its main search; else to the page that holds the most of its other
       searches, and the best of those the page holds becomes the main when its volume is at least half the old
       main's (live 2026-12-08: no page said the inherited group's top search, "sell estate house knoxville", so
       the group read as missing and was skipped while "Sell an Inherited House in Knoxville" existed).
    2. A supporting search the title or an H1 of exactly one other page of the right kind says word for word moves
       to that page: to the group already there, else to a new "page:<path>" group ("sell house as is knoxville"
       goes to the as-is page, not the home page).
    3. A page's main is a search the page says word for word when one of its searches is, so the map never asks to
       retitle a page around a search it does not say while it already says one of the same weight."""
    by_url: dict[str, dict] = {}
    for pg in pages or []:
        by_url.setdefault(str(pg.get("url") or ""), pg)
    by_url.pop("", None)
    cache: dict[int, dict[str, int]] = {}

    def holders(r: dict) -> dict[str, int]:
        if id(r) not in cache:
            cache[id(r)] = {u: lv for u, lv in ((u, hold(r, pg, area)) for u, pg in by_url.items()) if lv}
        return cache[id(r)]

    def top(r: dict) -> list[str]:
        h = holders(r)
        urls = _prefer(r["page_type"], h)
        best = max((h[u] for u in urls), default=0)
        return [u for u in urls if h[u] == best]

    def vol(r: dict) -> int:
        return int(r.get("volume") or 0)

    def usable(r: dict) -> bool:
        return not r["near_me"] and r["intent"] != "navigational"

    def switch(old: dict | None, new: dict) -> None:
        if old is not None:
            old["main"] = False
        new["main"] = True

    placed: dict[str, dict] = {}
    for g, members in by_group.items():
        main = next((x for x in members if x.get("main")), None)
        if main is None:
            continue
        hits = top(main)
        url = hits[0] if hits else ""
        if not hits:
            order = sorted((x for x in members if x is not main and usable(x)), key=main_key)
            tally: dict[str, list] = {}
            for i, x in enumerate(order):
                for u, lv in holders(x).items():
                    t = tally.setdefault(u, [0, 0, i])
                    t[0] += lv == 2
                    t[1] += 1
            urls = _prefer(main["page_type"], tally)
            if urls:
                url = max(urls, key=lambda u: (tally[u][0], tally[u][1], -tally[u][2]))
                best_lv = max(holders(x).get(url, 0) for x in order)
                cand = next(x for x in order if holders(x).get(url, 0) == best_lv)
                if vol(cand) * 2 >= vol(main):
                    switch(main, cand)
                    main = cand
                    hits = top(main) or [url]
                    url = url if url in hits else hits[0]
                else:
                    hits = [url]
        placed[g] = {"url": url, "hits": hits,
                     "home_page": bool(url) and main["page_type"] == "service" and not _path(url).strip("/")}
    # 2. Supporting searches another page says word for word
    page_of: dict[str, str] = {}
    for g, info in placed.items():
        if info["url"]:
            page_of.setdefault(info["url"], g)
    moves = []
    for g, members in by_group.items():
        here = (placed.get(g) or {}).get("url") or ""
        for x in members:
            if x.get("main") or not usable(x) or (here and holders(x).get(here) == 2):
                continue
            said = [u for u, lv in holders(x).items() if lv == 2 and _is_post(u) == (x["page_type"] == "post")]
            if len(said) == 1 and said[0] != here:
                moves.append((g, x, said[0]))
    for g, x, u in moves:
        by_group[g].remove(x)
        dest = page_of.get(u)
        if dest is None:
            dest = "page:%s" % _path(u)
            page_of[u] = dest
            by_group[dest] = []
            placed[dest] = {"url": u, "hits": [u], "home_page": False}
        x["group"] = dest
        by_group[dest].append(x)
    # 3. A page's main is a search it says word for word, when one of the same weight is there
    for g, info in placed.items():
        u, members = info["url"], by_group.get(g) or []
        if not u or not members:
            continue
        main = next((x for x in members if x.get("main")), None)
        if main is not None and holders(main).get(u) == 2:
            continue
        said = sorted((x for x in members if usable(x) and holders(x).get(u) == 2), key=main_key)
        if said and (main is None or vol(said[0]) * 2 >= vol(main)):
            switch(main, said[0])
            info["hits"] = top(said[0]) or [u]
            info["home_page"] = said[0]["page_type"] == "service" and not _path(u).strip("/")
    return placed


# ---------------------------------------------------------------------- the four tests
def _about(result: dict, want: set[str]) -> bool:
    if not want:
        return False
    got = set(_tokens(str(result.get("title") or "") + " " + " ".join(_path(str(result.get("url") or "")).split("/"))))
    got |= set(_tokens(re.sub(r"[-_/]+", " ", str(result.get("url") or ""))))
    return len(want & got) >= max(1, int(math.ceil(len(want) * 0.5)))


def results_check(answer: dict | None, keyword: str, area: dict) -> tuple[bool | None, str]:
    """(True when 3 or more of the top 10 are pages about the topic, False with the reason, None when unread)."""
    if not answer:
        return None, "the results were not read"
    top = [r for r in answer.get("organic") or [] if isinstance(r, dict)][:10]
    if not top:
        return None, "the search returned no organic results"
    want = {w for w in _content(keyword, area["names"]) if w not in {"buy", "company"}}
    dirs = sum(1 for r in top if is_directory(r.get("url") or r.get("domain") or ""))
    about = sum(1 for r in top if not is_directory(r.get("url") or r.get("domain") or "") and _about(r, want))
    if about >= DEDICATED_MIN:
        return True, "%d of the top 10 results are pages about it" % about
    if dirs >= 5:
        return False, ("the results are directories (%d of the top 10), so list the business on them instead of "
                       "building a page" % dirs)
    return False, ("only %d of the top 10 results are pages about this topic, so answer it inside a broader page"
                   % about)


def _offers(row: dict, profile: dict) -> tuple[bool, str]:
    served = (profile or {}).get("avatars") or ((profile or {}).get("content") or {}).get("avatars")
    if row.get("cluster") in avatars.ORDER and isinstance(served, list) and served and row["cluster"] not in served:
        return False, "the profile does not list the %s situation among the ones it serves" % avatars.name_of(
            row["cluster"]).lower()
    m = NOT_OFFERED.search(_norm(row["keyword"]))
    if m:
        b = (profile or {}).get("business") or {}
        said = _norm(" ".join([str(b.get("description") or ""), str(b.get("service_name") or "")]))
        if m.group(1) not in said:
            return False, "the business does not say it buys %s" % m.group(1)
    return True, ""


# ---------------------------------------------------------------------- the map
def estimate(max_serp_checks: int = MAX_SERP_CHECKS, *, dataforseo_on: bool = False,
             max_autocomplete: int = MAX_AUTOCOMPLETE, head_searches: int = HEAD_SEARCHES) -> dict:
    """What one map costs at list prices: {"searches", "usd", "text"}. With DataForSEO: two search volume tasks, one
    Labs ideas call and one related-keywords call (100 items each), difficulty for about 40 main keywords, the
    organic searches (People Also Ask clicked once for the head terms) and the autocomplete reads. Without it:
    SerpApi searches at $0.01 each; volume comes from Keyword Planner or Search Console for free, else 'no data'."""
    organic = int(head_searches) + int(max_serp_checks)
    if dataforseo_on:
        usd = (2 * 0.09 + 2 * (0.012 + 0.00012 * 100) + (0.012 + 0.00012 * 40) + organic * 0.002
               + int(head_searches) * 4 * 0.00015 + int(max_autocomplete) * 0.002)
        return {"searches": organic + int(max_autocomplete), "usd": round(usd, 2),
                "text": "about $%.2f of DataForSEO (two volume tasks $0.18, Labs about $0.05, difficulty about $0.02, "
                        "%d organic searches and %d autocomplete reads about $%.2f)" % (
                            usd, organic, int(max_autocomplete), organic * 0.002 + int(head_searches) * 4 * 0.00015
                            + int(max_autocomplete) * 0.002)}
    n = organic + int(max_autocomplete)
    return {"searches": n, "usd": round(n * SERPAPI_USD, 2),
            "text": "about %d SerpApi searches ($%.2f): %d autocomplete reads, %d People Also Ask searches and up to %d "
                    "results checks; volume from Keyword Planner or Search Console, else 'no data'" % (
                        n, n * SERPAPI_USD, int(max_autocomplete), int(head_searches), int(max_serp_checks))}


# ---------------------------------------------------------------------- what to do about each page
def _page_kind(m: dict) -> str:
    pt = m.get("page_type")
    if pt == "area":
        return "area page for %s" % (m.get("place") or "the place")
    if pt == "situation":
        return "situation page (%s)" % avatars.name_of(m.get("cluster")).lower()
    return {"post": "post", "service": "home page"}.get(str(pt), str(pt or "page"))


def action(m: dict, gsc_seen: bool = False) -> dict:
    """What to do about one page (COMMON_R4 rule 2): {"do", "done_when", "watch"}, the do with the page's real
    numbers and the watch with today's value ("no data" when nothing measured it, never 0); {} for a page that needs
    nothing (have, skip). gsc_seen says Search Console rows were read, so a page with none truly has none."""
    kw, status, why = m.get("keyword") or m.get("main") or "", m.get("status"), str(m.get("why") or "")
    vol = m.get("volume")
    demand = ("%s searches a month%s" % (_fmt(vol), (", %s" % m["volume_scope"]) if m.get("volume_scope") else "")
              if vol is not None else "volume: no data")
    nums = "%s; priority %s" % (demand, _fmt(m.get("priority")))
    url = m.get("target_url") or ""
    if status == "missing":
        if why.startswith("build it"):
            return {"do": "Build the %s for '%s' (%s)." % (_page_kind(m), kw, nums),
                    "done_when": "the page is live with '%s' in its title and main heading" % kw,
                    "watch": "Search Console impressions for '%s', today %s" % (
                        kw, "none (no page answers it)" if gsc_seen else "no data (connect Search Console)")}
        open_ = sum(1 for v in (m.get("tests") or {}).values() if v is None)
        return {"do": "Finish the four tests for the %s for '%s' before building it (%s): %s." % (
                    _page_kind(m), kw, nums, why.split(":", 1)[-1].strip() or "a test did not run"),
                "done_when": "all four tests have run and passed",
                "watch": "tests not yet run, today %d of 4" % open_}
    if status == "weak":
        at = m.get("position")
        if at is not None and at > 10:
            return {"do": "Improve %s for '%s' (%s)." % (url, kw, nums),
                    "done_when": "it ranks at 10 or better for '%s'" % kw,
                    "watch": "its average position for '%s', today %s" % (kw, at)}
        seen = m.get("page_impressions")
        return {"do": "Put '%s' in the title and main heading of %s (%s)." % (kw, url, nums),
                "done_when": "the page's title and main heading hold '%s'" % kw,
                "watch": "that page's Search Console impressions for the search, today %s" % (
                    _fmt(seen) if seen is not None else "no data")}
    if status == "conflict":
        urls = list(m.get("conflict_urls") or ([url] if url else []))
        return {"do": "Pick one page to answer '%s' and point the other%s to it: %s (%s)." % (
                    kw, "" if len(urls) <= 2 else "s", ", ".join(urls[:3]), nums),
                "done_when": "one page answers '%s'" % kw,
                "watch": "pages competing for '%s', today %d" % (kw, len(urls))}
    return {}


def build(profile: dict, *, client=None, serp=None, google=None, pages=None, max_serp_checks: int = MAX_SERP_CHECKS,
          gsc_rows=None, ads=None, earlier: dict | None = None, today: date | None = None,
          max_autocomplete: int = MAX_AUTOCOMPLETE, head_searches: int = HEAD_SEARCHES,
          cache_only: bool = False) -> dict:
    """The keyword map: {"built", "rows", "pages", "notes", "cost", "counts", "location", "sources"}. client is an
    inbound.dataforseo.Client (None: the free path), serp an inbound.serp.SerpApi, google a googleapi.Google for
    Search Console (gsc_rows instead hands the rows in), pages the business's crawled pages (siteaudit.crawl(...)
    ["pages"]; None crawls the site), ads a Google Ads client for Keyword Planner, earlier the page drafts made
    before ({label: text}) for the doorway check."""
    p = profile or {}
    area = _area(p)
    notes: list[str] = []
    serp_paid0 = int(getattr(serp, "paid", 0) or 0) if serp is not None else 0
    found = _Found()
    seeds = _seed_phrases(p)
    for s in seeds:
        found.add(s, "seed", 1)
    state = (area["state"] or "").lower()
    groups = keywords.universe(p)
    base_names = {n.lower() for n in [area["base"]] + area["counties"][:1] if n}
    for kws in groups.values():
        for kw in kws:
            low = _norm(kw)
            if state and low.endswith(" " + state) and _norm(low[:-len(state) - 1]) in found.rows:
                found.dropped["folded"] += 1
                continue
            pl = place_of(low, p).lower()
            tier = 4 if NEAR_ME.search(low) else (2 if pl in base_names else 3)
            found.add(low, "seed", tier)
    # Search Console: the searches the site already shows up for
    gsc_note = ""
    if gsc_rows is None:
        gsc_rows, gsc_note = _gsc_rows(p, google)
    by_query: dict[str, dict] = {}
    for r in gsc_rows or []:
        q = _norm(r.get("query"))
        if not q:
            continue
        d = by_query.setdefault(q, {"impressions": 0.0, "pages": {}})
        imps = float(r.get("impressions") or 0)
        d["impressions"] += imps
        pg = str(r.get("page") or "")
        if pg:
            e = d["pages"].setdefault(pg, {"impressions": 0.0, "_pos": 0.0, "_w": 0.0})
            e["impressions"] += imps
            e["_pos"] += float(r.get("position") or 0) * max(imps, 1.0)
            e["_w"] += max(imps, 1.0)
    for q, d in by_query.items():
        if _seller_words(q) or classify(q, p)["intent"] == "navigational":
            found.add(q, "search console", 0)
    if gsc_note:
        notes.append(gsc_note)
    # Autocomplete, People Also Ask and related searches for each cluster's head term
    cc, ci, county, city = _location(client, area, notes)
    serp_loc = ("%s, %s, United States" % (city, area.get("state_name") or "")) if city and area.get("state_name") else ""
    reader = _Reader(client, serp, cc or ci, serp_loc, notes, cache_only=cache_only)
    vocab = _vocab(p, seeds)
    hd = heads(p)
    if reader.has_source():
        for cluster, head in hd[:max(0, int(max_autocomplete))]:
            for s in reader.autocomplete(head):
                if _fits_vocab(s, vocab):
                    found.add(s, "autocomplete", 5)
                else:
                    found.dropped["vocab"] += 1
        for cluster, head in hd[:max(0, int(head_searches))]:
            ans = reader.organic(head, paa=True, place=place_of(head, p))
            for q in (ans or {}).get("paa") or []:
                text = str(q.get("question") or "")
                if text and _seller_words(text):
                    found.add(text, "people also ask", 5)
            for s in (ans or {}).get("related") or []:
                if s and _fits_vocab(s, vocab):
                    found.add(s, "related searches", 5)
    labs_vol: dict[str, int | None] = {}
    labs_diff: dict[str, int | None] = {}
    if client is not None and "DataForSEO" not in reader.dead:
        place_free = [_strip_place(h, area) for _, h in hd]
        try:
            ideas = list(client.keyword_ideas(place_free, limit=100) or [])
            ideas += list(client.related_keywords(hd[0][1], depth=2, limit=100) or [])
        except Exception as exc:  # noqa: BLE001
            reader._fail("DataForSEO", exc)
            ideas = []
        for it in ideas:
            kw = _norm(it.get("keyword"))
            if not kw:
                continue
            if not _fits_vocab(kw, vocab):
                found.dropped["vocab"] += 1
                continue
            if found.add(kw, "keyword ideas", 6):
                if it.get("volume") is not None:
                    labs_vol[kw] = int(it["volume"])
                if it.get("difficulty") is not None:
                    labs_diff[kw] = int(it["difficulty"])
    # Volume
    ordered = sorted(found.rows.values(), key=lambda r: r["tier"])
    measured = [r["keyword"] for r in ordered][:MAX_KEYWORDS]
    unmeasured = max(0, len(ordered) - MAX_KEYWORDS)
    vol: dict[str, tuple[int, str]] = {}
    scope_used: list[str] = []
    if client is not None and "DataForSEO" not in reader.dead:
        # Every service-area county is measured and the counts are added: a second county's town ("we buy houses
        # maryville") measured only in the first county read a fraction of its searches (live 2026-12-08). The
        # city is the fallback for a search no county gives a number for.
        summed: dict[str, int] = {}
        for code, label in (_county_codes(client, area, notes) or ([(cc, county)] if cc is not None else [])):
            try:
                got = client.search_volume(measured, location_code=code) or {}
            except Exception as exc:  # noqa: BLE001
                reader._fail("DataForSEO", exc)
                break
            n = 0
            for k, d in got.items():
                nk = _norm(k)
                if d.get("volume") is not None and nk in found.rows:
                    summed[nk] = summed.get(nk, 0) + int(d["volume"])
                    n += 1
            scope_used.append("%s (county): %d searches with a number" % (label, n))
        for k, v in summed.items():
            vol[k] = (v, "county")
        want = [k for k in measured if k not in vol]
        if ci is not None and want and "DataForSEO" not in reader.dead:
            try:
                got = client.search_volume(want, location_code=ci) or {}
            except Exception as exc:  # noqa: BLE001
                reader._fail("DataForSEO", exc)
                got = {}
            n0 = len(vol)
            for k, d in got.items():
                if d.get("volume") is not None and _norm(k) in found.rows and _norm(k) not in vol:
                    vol[_norm(k)] = (int(d["volume"]), "city")
            scope_used.append("%s (city): %d searches with a number" % (city, len(vol) - n0))
    if [k for k in measured if k not in vol]:
        planner = _planner(p, [k for k in measured if k not in vol and found.rows[k]["tier"] <= 2], ads, notes)
        for k, n in planner.items():
            if n is not None and k in found.rows and k not in vol:
                vol[k] = (n, "city")
            elif n is not None and _fits_vocab(k, vocab) and found.add(k, "keyword planner", 6):
                vol[k] = (n, "city")
    for q, d in by_query.items():
        if q in found.rows and q not in vol and d["impressions"] > 0:
            vol[q] = (int(round(d["impressions"])), "gsc")
    difficulty: dict[str, int] = {k: v for k, v in labs_diff.items() if v is not None}
    # Classify, group and pick the main keyword of each page
    rows: list[dict] = []
    for r in found.rows.values():
        kw = r["keyword"]
        c = classify(kw, p)
        v = vol.get(kw)
        scope = v[1] if v else None
        volume = v[0] if v else None
        if volume is None and kw in labs_vol and labs_vol[kw] is not None:
            volume, scope = labs_vol[kw], "country"
        q = by_query.get(kw) or {}
        rows.append({"keyword": kw, "volume": volume, "volume_scope": scope, "difficulty": None,
                     "intent": c["intent"], "page_type": c["page_type"], "cluster": c["cluster"], "main": False,
                     "target_url": "", "status": "skip", "priority": None, "place": c["place"],
                     "near_me": c["near_me"], "group": "", "why": "", "sources": list(r["sources"]),
                     "impressions": int(round(q["impressions"])) if q else None})
    by_group: dict[str, list[dict]] = {}
    posts: dict[str, list[list[dict]]] = {}
    for r in sorted(rows, key=lambda x: (x["volume"] is None, -(x["volume"] or 0), len(x["keyword"]))):
        pt = r["page_type"]
        if pt == "skip":
            r["group"] = "skip"
            r["why"] = "the business's own name: the home page and the Business Profile answer it"
            continue
        if pt == "area":
            r["group"] = "area:%s" % r["place"].lower()
        elif pt == "situation":
            r["group"] = "situation:%s" % r["cluster"]
        elif pt == "service":
            r["group"] = "service"
        else:
            words = _content(r["keyword"], area["names"])
            bucket = posts.setdefault(r["cluster"], [])
            home = None
            for i, grp in enumerate(bucket):
                if _jaccard(words, _content(grp[0]["keyword"], area["names"])) >= 0.5:
                    home = i
                    break
            if home is None:
                bucket.append([r])
                home = len(bucket) - 1
            else:
                bucket[home].append(r)
            r["group"] = "post:%s:%d" % (r["cluster"], home + 1)
        by_group.setdefault(r["group"], []).append(r)
    base_rank_names = {n.lower() for n in [area["base"]] + area["counties"] if n}
    phrase_rank, place_rank = _ranks(p, area)
    for r in rows:
        r["rank"] = place_rank(r.get("place") or "") * 100 + min(99, phrase_rank(r["keyword"]))

    def main_key(r: dict):
        pl = (r.get("place") or "").lower()
        home = 0 if pl in base_rank_names else (1 if not pl else 2)
        return (INTENT_RANK.get(r["intent"], 5), home, r["volume"] is None, -(r["volume"] or 0),
                phrase_rank(r["keyword"]), len(r["keyword"]))

    mains: list[dict] = []
    for g, members in by_group.items():
        pick = [m for m in members if not m["near_me"] and m["intent"] != "navigational"]
        if not pick:
            for m in members:
                m["status"], m["why"] = "skip", "a 'near me' search: its number is national, never a page's target"
            continue
        main = sorted(pick, key=main_key)[0]
        main["main"] = True
        mains.append(main)
    # The pages that already answer each group (page first: before difficulty, so a main a page changes is measured)
    if pages is None:
        pages = _crawl(p, notes)
    pages = [pg for pg in pages or [] if isinstance(pg, dict) and str(pg.get("url") or "")]
    if not pages:
        notes.append("no pages of the business's own site were read, so every page reads as missing until the site "
                     "is crawled (business.site in the profile)")
    page_by_url: dict[str, dict] = {}
    for pg in pages:
        page_by_url.setdefault(str(pg["url"]), pg)
    placed = place_groups(by_group, pages, area, main_key)
    mains = [x for members in by_group.values() for x in members if x.get("main")]
    # Difficulty for the main keywords (national)
    if client is not None and "DataForSEO" not in reader.dead:
        need = [m["keyword"] for m in mains if m["keyword"] not in difficulty][:1000]
        if need:
            try:
                got = client.keyword_difficulty(need) or {}
                for k, v in got.items():
                    if v is not None:
                        difficulty[_norm(k)] = int(v)
            except Exception as exc:  # noqa: BLE001
                reader._fail("DataForSEO", exc)
    for r in rows:
        if r["keyword"] in difficulty:
            r["difficulty"] = difficulty[r["keyword"]]
        r["priority"] = priority(r)
    # Each page's status: conflict, weak or have; a group no page holds is missing until the four tests say
    for m in mains:
        info = placed.get(m["group"]) or {"url": "", "hits": [], "home_page": False}
        hits = list(dict.fromkeys(info["hits"]))
        exact_hits = {u for u in hits if u in page_by_url and titled(m, page_by_url[u], area)}
        evidence: dict[str, dict] = {}
        for k in [x["keyword"] for x in by_group[m["group"]]]:
            for u, e in (by_query.get(k) or {}).get("pages", {}).items():
                ev = evidence.setdefault(u, {"impressions": 0.0, "_pos": 0.0, "_w": 0.0, "main": False})
                ev["impressions"] += e["impressions"]
                ev["_pos"] += e["_pos"]
                ev["_w"] += e["_w"]
                ev["main"] = ev["main"] or k == m["keyword"]
        ranked = sorted(evidence.items(), key=lambda kv: -kv[1]["impressions"])
        pos = {u: round(e["_pos"] / e["_w"], 1) for u, e in ranked if e["_w"]}
        main_q = (by_query.get(m["keyword"]) or {}).get("pages", {})
        split = sorted(main_q.items(), key=lambda kv: -kv[1]["impressions"])
        if info.get("home_page"):
            home_pg = page_by_url.get(info["url"]) or {}
            if ranked and not exact_hits and not _heading_holds(m, home_pg, area)[0]:
                hits = []      # the home page holds a service search only by default: Search Console's page wins
            else:
                m["home_page"] = True
        if len(hits) >= 2:
            m["status"], m["target_url"] = "conflict", hits[0]
            m["why"] = "%d pages target '%s' (%s): the Search Console cleanup picks one" % (
                len(hits), m["keyword"], ", ".join(hits[:3]))
            m["conflict_urls"] = hits
        elif len(split) >= 2 and split[1][1]["impressions"] >= 0.3 * max(1.0, split[0][1]["impressions"]):
            m["status"], m["target_url"] = "conflict", split[0][0]
            m["why"] = "two pages split '%s' in Search Console: the Search Console cleanup picks one" % m["keyword"]
            m["conflict_urls"] = [u for u, _ in split[:3]]
        elif hits or ranked:
            url = hits[0] if hits else ranked[0][0]
            m["target_url"] = url
            at = pos.get(url)
            m["position"] = at
            m["page_impressions"] = int(round(evidence[url]["impressions"])) if url in evidence else None
            if at is not None and at > 10:
                m["status"], m["why"] = "weak", "the page ranks at %s" % at
            elif url not in exact_hits:
                m["status"], m["why"] = "weak", ("the home page is the service page, and its title lacks '%s'"
                                                 if m.get("home_page") else "the page's title lacks '%s'") % m["keyword"]
            else:
                m["status"], m["why"] = "have", ("the page ranks at %s" % at) if at is not None else \
                    "a page targets it (no ranking data)"
        else:
            m["status"] = "missing"
    # The four tests for each missing page, best first
    existing = {pg["url"]: page_text(pg) for pg in pages if page_text(pg).strip()}
    existing.update({str(k): str(v) for k, v in (earlier or {}).items() if str(v or "").strip()})
    checks_left = max(0, int(max_serp_checks))
    checked = unread = 0
    fill = _median_difficulty(rows)
    order = lambda r: _sort_key(r, fill)  # noqa: E731
    missing = sorted([m for m in mains if m["status"] == "missing"], key=order)
    for m in missing:
        tests: dict[str, bool | None] = {}
        reasons: list[str] = []
        ok, why = _offers(m, p)
        tests["offers"] = ok
        if not ok:
            reasons.append(why)
        if m["volume"] is not None and m["volume_scope"] in ("county", "city", "gsc"):
            tests["demand"] = m["volume"] >= MIN_DEMAND or m["volume_scope"] == "gsc"
            if not tests["demand"]:
                reasons.append("%d searches a month at the %s is under %d" % (m["volume"], m["volume_scope"], MIN_DEMAND))
        elif m.get("impressions"):
            tests["demand"] = True
        else:
            tests["demand"] = None
        if not reasons:
            tests["distinct"], why = _distinct(m, p, existing, area)
            if tests["distinct"] is False:
                reasons.append(why)
        if not reasons:
            if checks_left > 0 and reader.has_source():
                ans = reader.organic(m["keyword"], place=m.get("place") or "")
                checks_left -= 1 if ans is not None else 0
                checked += 1 if ans is not None else 0
                tests["dedicated"], why = results_check(ans, m["keyword"], area)
                if tests["dedicated"] is False:
                    reasons.append(why)
            else:
                tests["dedicated"] = None
                unread += 1
        m["tests"] = tests
        draft = m.pop("_draft", "")
        if reasons:
            m["status"], m["why"] = "skip", reasons[0]
        else:
            if m["page_type"] == "area" and draft:
                existing["the %s page (planned in this map)" % m["place"]] = draft
            unknown = [k for k, v in tests.items() if v is None]
            left = "no search left this run" if reader.has_source() else "no search source on this run"
            m["why"] = ("build it: every test passed" if not unknown else
                        "partly checked, not yet: %s" % ", ".join({"demand": "demand (no volume data)",
                                                                   "dedicated": "the results (%s)" % left,
                                                                   "distinct": "the doorway check"}.get(k, k)
                                                                  for k in unknown))
    # Supporting searches follow their page
    for g, members in by_group.items():
        main = next((x for x in members if x["main"]), None)
        if not main:
            continue
        for x in members:
            if x is main:
                continue
            x["target_url"], x["status"] = main["target_url"], main["status"]
            x["why"] = x["why"] or "supports '%s'" % main["keyword"]
            if x["near_me"]:
                x["why"] = "a 'near me' search: its number is national, never a page's target; supports '%s'" % \
                           main["keyword"]
    rows.sort(key=order)
    gsc_seen = bool(gsc_rows)
    pages_out = [{"group": m["group"], "page_type": m["page_type"], "cluster": m["cluster"], "place": m["place"],
                  "main": m["keyword"], "volume": m["volume"], "volume_scope": m["volume_scope"],
                  "difficulty": m["difficulty"], "priority": m["priority"], "status": m["status"],
                  "target_url": m["target_url"], "why": m["why"], "tests": m.get("tests") or {},
                  "keywords": len(by_group.get(m["group"]) or []), "intent": m["intent"],
                  "position": m.get("position"), "action": action(m, gsc_seen)}
                 for m in sorted(mains, key=order)]
    # What was not measured, and what would measure it
    no_vol = sum(1 for r in rows if r["volume"] is None)
    if rows and no_vol:
        notes.append("%d of %d searches have no volume data%s" % (
            no_vol, len(rows), "" if client is not None else " (connect DataForSEO, or Keyword Planner, to measure "
                                                           "local volume)"))
    if unmeasured:
        notes.append("%d searches past the first %d were not measured (one volume task holds %d)" % (
            unmeasured, MAX_KEYWORDS, MAX_KEYWORDS))
    if not any(r["difficulty"] is not None for r in rows):
        notes.append("difficulty: no data (connect DataForSEO), so every priority reads 'no data' and pages are "
                     "ordered by volume")
    if unread:
        notes.append("the results check did not run for %d candidate page%s (%s)" % (
            unread, "" if unread == 1 else "s", "no search source on this run" if not reader.has_source() else
            "the run's limit of %d searches" % int(max_serp_checks)))
    if reader.refused:
        notes.append("%d search%s not made: this box does not spend (dry), so only cached answers were read" % (
            reader.refused, " was" if reader.refused == 1 else "es were"))
    if scope_used:
        notes.append("volume measured for %s" % "; then ".join(scope_used))
    dropped = found.dropped
    if dropped["negative"] or dropped["trademark"]:
        notes.append("%d searches were dropped for a negative word (realtors, rentals, jobs, buying a house) and %d for "
                     "another company's name" % (dropped["negative"], dropped["trademark"]))
    if dropped["vocab"]:
        notes.append("%d suggested searches used words or places the business never uses and were left out" % dropped["vocab"])
    cost = {"dataforseo_usd": round(float(getattr(client, "spent", 0.0) or 0.0), 4) if client is not None else 0.0,
            "dataforseo_calls": len(getattr(client, "calls", []) or []) if client is not None else 0,
            "serpapi_searches": max(0, int(getattr(serp, "paid", 0) or 0) - serp_paid0) if serp is not None else 0}
    cost["serpapi_usd"] = round(cost["serpapi_searches"] * float(getattr(serp, "usd", SERPAPI_USD) or SERPAPI_USD), 4) \
        if serp is not None else 0.0
    counts = {s: sum(1 for m in mains if m["status"] == s) for s in STATUS_ORDER}
    counts.update(keywords=len(rows), pages=len(mains), with_volume=len(rows) - no_vol)
    return {"built": _now(), "day": (today or date.today()).isoformat(), "rows": rows, "pages": pages_out,
            "notes": notes, "cost": cost, "counts": counts,
            "location": {"county": county, "county_code": cc, "city": city, "city_code": ci},
            "sources": sorted({s for r in rows for s in r["sources"]}), "searched": checked}


def _distinct(m: dict, profile: dict, existing: dict, area: dict) -> tuple[bool | None, str]:
    """Would the page be at least 50% different from its siblings? An area or situation page is drafted from the
    template (content.page_draft) and held against the site's pages, earlier drafts and the pages this map already
    plans; a post is held against the pages that already answer the question."""
    pt = m["page_type"]
    if pt == "service":
        return True, ""
    if pt == "post":
        want = _content(m["keyword"], area["names"])
        for url, text in existing.items():
            head = str(text).split("\n", 2)
            if _jaccard(want, _content(" ".join(head[:2]), area["names"])) >= 0.5:
                return False, "an existing page already answers it (%s)" % url
        return True, ""
    topic = ("we buy houses in %s" % m["place"]) if pt == "area" else m["keyword"]
    try:
        d = content.page_draft(topic, profile, existing)
    except Exception as exc:  # noqa: BLE001  (a draft that cannot be built leaves the test unread)
        return None, "the doorway check could not run (%s)" % type(exc).__name__
    review = d.get("review") or {}
    if review.get("refused"):
        dup = (review.get("near_duplicates") or [{}])[0]
        other = dup.get("b") if dup.get("a") == "this draft" else dup.get("a")
        pct = int(round(100 * float(dup.get("similarity") or 0)))
        more = review.get("more_words") or 0
        why = "too close to %s (%d%% the same once place names are masked)" % (other or "another page", pct)
        if pt == "area" and more:
            why += ": it needs about %d more words of real %s facts the other page lacks before it is worth building" % (
                more, m["place"])
        return False, why
    if pt == "area":
        # Area pages are where scaled doorways happen: each planned one joins the siblings the next is held against,
        # once it survives every test (build() adds it; live 2026-12-08: a town page the results test then skipped
        # still blocked every later town as "too close to the Louisville page (planned in this map)"). Situation
        # pages are each a different seller situation by construction, so they are held only against the site's
        # pages and the earlier drafts.
        m["_draft"] = d.get("text") or ""
    return True, ""


def _crawl(profile: dict, notes: list[str]) -> list[dict]:
    site = str(((profile or {}).get("business") or {}).get("site") or "").strip()
    if not site:
        return []
    try:
        from . import siteaudit
        limit = int((((profile or {}).get("links") or {}).get("max_pages")) or MAX_PAGES)
        return siteaudit.crawl(site, max_pages=max(1, min(limit, 200)), profile=profile).get("pages") or []
    except Exception as exc:  # noqa: BLE001
        notes.append("the site could not be crawled (%s)" % str(exc)[:120])
        return []


# ---------------------------------------------------------------------- the store
def _db_exists() -> bool:
    try:
        from . import history
    except ImportError:  # a skill folder keeps no inbound history
        return False
    return (history.data_dir() / "inbound.db").exists()


def save(result: dict) -> dict:
    """Keeps the map in the inbound history (kv "keyword_map") and a dated snapshot of its counts. A folder without
    the history (a skill) keeps nothing: write rows_csv() and markdown() instead."""
    try:
        from . import history
    except ImportError:
        return result
    history.kv_set(KV_KEY, json.dumps(result, default=str))
    try:
        history.snapshot("keyword_map", str(result.get("day") or date.today().isoformat()),
                         {"counts": result.get("counts") or {}, "cost": result.get("cost") or {}})
    except Exception:  # noqa: BLE001  (the snapshot is a nicety; the map itself is saved)
        pass
    return result


def load() -> dict:
    """The saved map ({} when none), never creating the store."""
    if not _db_exists():
        return {}
    try:
        from . import history
    except ImportError:
        return {}
    try:
        d = json.loads(history.kv_get(KV_KEY) or "{}")
    except Exception:  # noqa: BLE001  (a broken store reads as no map)
        return {}
    return d if isinstance(d, dict) else {}


def load_map() -> list[dict]:
    """The saved map's rows (COMMON_R4 contract 2), [] with no map yet."""
    return list(load().get("rows") or [])


def money_keywords(n: int = 3) -> list[str]:
    """The top local buying searches (the home page's searches with the most local volume), for the map gap and the
    rank grid. With no map: the profile's keywords.core."""
    n = max(1, int(n or 3))
    rows = load_map()
    out: list[str] = []
    if rows:
        cands = [r for r in rows if r.get("page_type") == "service" and not r.get("near_me")
                 and r.get("intent") in ("local", "unknown") and r.get("volume_scope") in ("county", "city", "gsc")
                 and r.get("volume") is not None]
        cands.sort(key=lambda r: -(r.get("volume") or 0))
        out = [r["keyword"] for r in cands]
        if len(out) < n:
            main = [r["keyword"] for r in rows if r.get("main") and r.get("page_type") in ("service", "area")]
            out += [k for k in main if k not in out]
    if len(out) < n:
        try:
            from . import profile as prof
        except ImportError:  # a skill folder without the profile reader
            prof = None
        try:
            core = (((prof.load() or {}).get("keywords") or {}).get("core")) or [] if prof else []
        except Exception:  # noqa: BLE001
            core = []
        out += [_norm(k) for k in core if _norm(k) and _norm(k) not in out]
    return out[:n]


def content_gaps(limit: int = 30) -> list[dict]:
    """Questions AI answers leave the business out of (COMMON_R4 contract 7): [{id, question, avatar, engines,
    cited}], [] when none were saved."""
    if not _db_exists():
        return []
    try:
        from . import history
    except ImportError:
        return []
    try:
        rows = history.drafts("content_gap", limit=limit)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for d in rows:
        b = d.get("body") or {}
        q = " ".join(str(b.get("question") or d.get("subject") or "").split())
        if q:
            aid = str(b.get("avatar") or "") or avatars.avatar_of_words(q) or avatars.GENERAL
            out.append({"id": d.get("id"), "question": q, "avatar": aid if aid in avatars.ORDER else avatars.GENERAL,
                        "engines": b.get("engines") or [], "cited": b.get("cited") or []})
    return out


# ---------------------------------------------------------------------- for a person
CSV_COLS = ["keyword", "main", "page_type", "cluster", "intent", "volume", "volume_scope", "difficulty", "priority",
            "status", "target_url", "place", "why", "sources"]


def rows_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_COLS, lineterminator="\n")
    w.writeheader()
    for r in rows or []:
        out = {k: r.get(k) for k in CSV_COLS}
        for k in ("volume", "difficulty", "priority"):
            out[k] = "no data" if r.get(k) is None else r.get(k)
        out["volume_scope"] = r.get("volume_scope") or ""
        out["main"] = "yes" if r.get("main") else ""
        out["sources"] = "; ".join(r.get("sources") or [])
        w.writerow(out)
    return buf.getvalue()


def _fmt(v) -> str:
    return "no data" if v is None else ("{:,}".format(v) if isinstance(v, int) else str(v))


def markdown(result: dict, business: str = "") -> str:
    c = result.get("counts") or {}
    out = ["# Keyword map%s" % (" for %s" % business if business else ""), "",
           "%d searches, %d pages: %d missing, %d weak, %d conflict, %d have, %d skipped." % (
               c.get("keywords", 0), c.get("pages", 0), c.get("missing", 0), c.get("weak", 0), c.get("conflict", 0),
               c.get("have", 0), c.get("skip", 0)), "",
           "One main keyword per page, chosen on intent, then the home place, then volume. A page is built only when "
           "four tests hold: demand, results that show pages dedicated to the topic, the business offers it, and the "
           "page would be at least 50% different from its siblings. Missing data reads 'no data', never 0.", ""]
    for n in result.get("notes") or []:
        out.append("- %s" % n)
    todo = [pg for pg in result.get("pages") or [] if pg.get("action")]
    if todo:
        out += ["", "## What to do, best first", "",
                "Each action names its numbers, when it is done, and the number to watch. Run the map again in 30 "
                "days to see what moved.", ""]
        for pg in todo[:15]:
            a = pg["action"]
            out.append("- %s Done when: %s. Watch: %s." % (a["do"], a["done_when"], a["watch"]))
        if len(todo) > 15:
            out.append("- and %d more in the table below" % (len(todo) - 15))
    out += ["", "## Pages", "", "| Status | Page | Main keyword | Volume | Priority | Page now | Why |",
            "| --- | --- | --- | --- | --- | --- | --- |"]
    for pg in result.get("pages") or []:
        kind = {"area": "area page, %s" % pg.get("place"), "situation": "situation page, %s" % avatars.name_of(
            pg.get("cluster")).lower(), "service": "service (home) page", "post": "post, %s" % avatars.name_of(
            pg.get("cluster")).lower()}.get(pg.get("page_type"), pg.get("page_type"))
        vol = _fmt(pg.get("volume")) + ((" (%s)" % pg["volume_scope"]) if pg.get("volume_scope") else "")
        out.append("| %s | %s | %s | %s | %s | %s | %s |" % (pg["status"], kind, pg["main"], vol, _fmt(pg.get("priority")),
                                                            pg.get("target_url") or "none", (pg.get("why") or "").replace("|", "/")))
    cost = result.get("cost") or {}
    out += ["", "## Cost", "", "DataForSEO: $%.4f in %d calls. SerpApi: %d searches ($%.2f)." % (
        cost.get("dataforseo_usd", 0.0), cost.get("dataforseo_calls", 0), cost.get("serpapi_searches", 0),
        cost.get("serpapi_usd", 0.0)), ""]
    return "\n".join(out).rstrip() + "\n"


def answer_lines(result: dict, limit: int = 12) -> list[str]:
    """At most `limit` short lines: how many searches, the top missing pages, conflicts, what had no data, the cost."""
    c = result.get("counts") or {}
    out = ["%d searches mapped to %d pages: %d missing, %d weak, %d conflict, %d have, %d skipped." % (
        c.get("keywords", 0), c.get("pages", 0), c.get("missing", 0), c.get("weak", 0), c.get("conflict", 0),
        c.get("have", 0), c.get("skip", 0))]
    miss = [pg for pg in result.get("pages") or [] if pg["status"] == "missing"]
    if miss:
        out.append("Top pages to build:")
        for pg in miss[:4]:
            a = pg.get("action") or {}
            tail = (" Done when: %s. Watch: %s." % (a["done_when"], a["watch"])) if a.get("done_when") else ""
            out.append("- %s (%s; volume %s, priority %s).%s" % (pg["main"], pg["page_type"], _fmt(pg.get("volume")),
                                                                 _fmt(pg.get("priority")), tail))
    conf = [pg for pg in result.get("pages") or [] if pg["status"] == "conflict"]
    if conf:
        out.append("Conflicts for the Search Console cleanup: %s." % "; ".join(
            "'%s' (%s)" % (pg["main"], pg.get("target_url") or "") for pg in conf[:3]))
    nodata = [n for n in result.get("notes") or [] if "no data" in n or "not measured" in n or "did not run" in n
              or "not connected" in n]
    for n in nodata[:2]:
        out.append("%s." % (n[:1].upper() + n[1:]).rstrip("."))
    cost = result.get("cost") or {}
    out.append("Cost: DataForSEO $%.2f, SerpApi %d searches ($%.2f)." % (
        cost.get("dataforseo_usd", 0.0), cost.get("serpapi_searches", 0), cost.get("serpapi_usd", 0.0)))
    return out[:limit]
