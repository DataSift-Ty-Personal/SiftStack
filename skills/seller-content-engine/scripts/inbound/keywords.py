"""The keyword universe for a company that buys houses from homeowners: what sellers type, grouped by
intent and place, with match types and the negative list that keeps buyers, renters, job seekers and
students of wholesaling from eating the budget.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

Ad groups follow intent, because the ad and the landing page should answer the search:
  core       "we buy houses", "cash home buyers", "companies that buy houses"
  speed      "sell my house fast", "need to sell my house quickly"
  as_is      "sell house as is", "sell house that needs repairs"
  situation  one group per seller avatar (inbound/avatars.py): inherited (a death, a probate, an estate), needs
             work, a rental with tenants, an empty house, moving, a co-owned house, a date to sell by
  no_agent   "sell my house without a realtor", "sell house without an agent"
An expired listing and a house for sale by its owner are left out on purpose: their searches ("fsbo", "for
sale by owner", "expired listing", "relist") are negatives.
  valuation  "what is my house worth" (early stage; low budget, its own group)
Each avatar carries place-free phrase seeds (phrase and exact match) and exact seeds (exact match only,
exact_only); the places are added here. Situation keywords are fine to bid on in search. The copy that
answers them must not say the searcher is in that situation (Meta forbids it outright; on Google it reads as
presumptuous), and the co-owned and date groups echo nothing at all: see compliance.py and copybank.py.

Trademark caution: "We Buy Ugly Houses" is a registered mark of HomeVestors of America. Bidding on it
is legal; using it in ad text or as your own slogan is not. TRADEMARKS lists what not to write.
"""
from __future__ import annotations

import re

CORE = ["we buy houses", "cash home buyers", "companies that buy houses", "cash for houses", "sell house for cash",
        "sell my house for cash", "home buying companies", "house buyers", "buy my house", "who buys houses",
        "cash house buyers", "we buy homes", "cash offer for my house", "sell my home for cash"]
SPEED = ["sell my house fast", "sell house fast", "need to sell my house fast", "sell my home fast",
         "sell my house quickly", "how to sell a house fast", "quick house sale", "sell house in 7 days"]
AS_IS = ["sell house as is", "sell my house as is", "sell house that needs repairs", "sell house in bad condition",
         "sell a house that needs work", "sell fixer upper house", "sell house without repairs", "sell old house"]
# The situation groups when inbound/avatars.py is not alongside (a skill that carries only this file): the same
# group names the avatars use, every seed matched phrase and exact.
SITUATION = {
    "inherited": ["sell inherited house", "sell inherited property", "selling a house after a death in the family",
                  "sell parents house", "sell house in probate", "probate house sale", "sell estate house",
                  "sell house after death of parent", "sell deceased parents house", "executor selling house"],
    "tenants": ["sell rental property with tenants", "sell house with tenants", "sell rental house",
                "tired of being a landlord", "sell investment property fast"],
    "coowned": ["sell house during divorce", "selling house in divorce", "sell jointly owned house"],
    "relocation": ["sell house relocating", "sell house moving out of state", "sell house before moving"],
    "foreclosure": ["sell house before foreclosure", "sell house in foreclosure", "sell house with back taxes"],
    "condition": ["sell house with code violations", "sell fire damaged house", "sell house with foundation problems",
                  "sell hoarder house", "sell house with mold", "sell house with water damage"],
    "vacant": ["sell vacant house", "sell empty house", "sell abandoned house"],
}
# No "by owner" or "myself" searches: a house for sale by its owner is left out on purpose (avatars.DROPPED_WHY).
NO_AGENT = ["sell my house without a realtor", "sell house without an agent"]
VALUATION = ["what is my house worth", "cash offer estimate for my house", "how much will a cash buyer pay for my house"]
INTENT_GROUPS = {"core": CORE, "speed": SPEED, "as_is": AS_IS, "no_agent": NO_AGENT, "valuation": VALUATION}

NEGATIVES = [
    # buyers and renters
    "homes for sale", "houses for sale", "house for sale", "buy a house", "buying a house", "first time home buyer",
    # any "<thing> for sale" is a buyer's search ("property for sale near me" read 33,100 a month into a seller
    # keyword map, live 2026-12-08); "for sale by owner" is a phrase negative below for its own reason
    "for sale",
    "for rent", "rentals", "apartment", "apartments", "rent to own", "section 8", "roommate",
    # navigational to portals and brokers
    "zillow", "redfin", "realtor.com", "trulia", "craigslist", "facebook marketplace", "mls",
    # jobs and learners
    "jobs", "job", "career", "careers", "salary", "hiring", "license", "course", "class", "training", "school",
    "how to become", "wholesaling", "wholesale real estate", "flipping houses", "how to flip", "investing course",
    "mentor", "book", "podcast", "reddit", "youtube",
    # finance shoppers (not sellers)
    "mortgage rates", "refinance", "heloc", "home equity loan", "reverse mortgage", "loan", "loans", "credit",
    "down payment", "pre approval",
    # property types and goods we do not buy
    "mobile home parts", "tiny house", "shed", "storage", "barn", "kit", "plans", "cabin rental", "camper", "rv",
    # help programs (never a bare "free": sellers search "free cash offer")
    "grant", "grants", "assistance program", "habitat for humanity", "donate", "charity",
    # buyers of foreclosures
    "foreclosed homes", "foreclosure listings", "bank owned homes", "auction homes", "tax sale list", "hud homes",
    # services that are not us
    "movers", "moving company", "appraiser", "home warranty", "insurance", "lawyer",
    "attorney", "property management",
    # sellers left out on purpose: an expired listing or a house for sale by its owner (avatars.DROPPED_WHY)
    "fsbo", "relist", "relisting",
]
# Phrase negatives: a broad "realtor" would block "sell my house without a realtor", so the agent
# searches are excluded as phrases, never as single words.
PHRASE_NEGATIVES = ["realtor near me", "real estate agent near me", "best realtor", "top real estate agent",
                    "real estate agents in", "listing agent", "buyers agent",
                    # someone choosing an agent, and someone building rather than selling (live 2026-12-08: both
                    # reached a seller keyword map as pages to build); "without a real estate agent" still passes
                    "best real estate agent", "find a real estate agent", "build a house", "building a house",
                    "for sale by owner", "by owner", "expired listing", "listing expired"]
TRADEMARKS = ["we buy ugly houses", "ugly houses", "homevestors", "opendoor", "offerpad", "express homebuyers",
              "sundae"]


def places_of(profile: dict) -> list[str]:
    area = profile.get("service_area") or {}
    out = list(area.get("cities") or [])
    out += ["%s county" % c.lower() if not c.lower().endswith("county") else c.lower() for c in area.get("counties") or []]
    return [p.lower() for p in out if p]


def with_places(phrases: list[str], places: list[str], state: str = "", near_me: bool = True) -> list[str]:
    """Each phrase as typed with a place: 'we buy houses knoxville', 'we buy houses knoxville tn',
    plus the 'near me' form."""
    out = []
    for p in phrases:
        if near_me:
            out.append("%s near me" % p)
        for place in places:
            out.append("%s %s" % (p, place))
            if state and "county" not in place:
                out.append("%s %s %s" % (p, place, state.lower()))
    return out


def situation_seeds() -> dict[str, dict[str, list[str]]]:
    """Situation ad group -> {"phrase": [...], "exact": [...]}: the seller avatars' place-free seeds, in their
    launch order (inbound/avatars.py), else SITUATION with every seed as a phrase."""
    try:
        from . import avatars
    except ImportError:
        return {"situation_%s" % k: {"phrase": list(v), "exact": []} for k, v in SITUATION.items()}
    out: dict[str, dict[str, list[str]]] = {}
    for aid in avatars.ORDER:
        g = avatars.AVATARS[aid]["google"]
        out[g["group"]] = {"phrase": list(g.get("phrase") or []), "exact": list(g.get("exact") or [])}
    return out


def exact_only(profile: dict) -> set[str]:
    """The keywords that go in exact match only: the avatars' exact seeds with the places added, the way
    universe() adds them (a long question is worth bidding on as typed, not as a phrase inside other searches)."""
    area = profile.get("service_area") or {}
    places = places_of(profile)
    out: set[str] = set()
    for seeds in situation_seeds().values():
        for kw in with_places(seeds["exact"], places[:3], area.get("state", ""), near_me=True):
            out.add(re.sub(r"\s+", " ", kw).strip())
    return out


def universe(profile: dict, include_situations: bool = True) -> dict[str, list[str]]:
    """Ad group name -> keywords (plain text, lowercase), places applied, duplicates removed."""
    area = profile.get("service_area") or {}
    places = places_of(profile)
    state = area.get("state", "")
    groups: dict[str, list[str]] = {}
    for name, phrases in INTENT_GROUPS.items():
        groups[name] = with_places(phrases, places, state)
    if include_situations:
        for name, seeds in situation_seeds().items():
            groups[name] = with_places(seeds["phrase"] + seeds["exact"], places[:3], state, near_me=True)
    extra = (profile.get("keywords") or {})
    for k in extra.get("extra") or []:
        groups.setdefault("extra", []).append(k.lower())
    seen: set[str] = set()
    for name in list(groups):
        uniq = []
        for kw in groups[name]:
            kw = re.sub(r"\s+", " ", kw).strip()
            if kw and kw not in seen and not negative_hit(kw):
                seen.add(kw)
                uniq.append(kw)
        groups[name] = uniq
    return groups


def match_types(keyword: str, kinds=("phrase", "exact")) -> list[tuple[str, str]]:
    """Google Ads match types as Editor writes them: exact [kw], phrase "kw", broad kw."""
    out = []
    for k in kinds:
        out.append((k, "[%s]" % keyword if k == "exact" else ('"%s"' % keyword if k == "phrase" else keyword)))
    return out


def negative_hit(query: str) -> str:
    """The negative that would block this search term, or '' (used to mine search terms too)."""
    q = " %s " % re.sub(r"[^a-z0-9.]+", " ", (query or "").lower())
    for n in PHRASE_NEGATIVES:
        if " %s " % n in q:
            return n
    for n in NEGATIVES:
        if " %s " % n in q:
            return n
    return ""


def trademark_hit(text: str) -> str:
    low = (text or "").lower()
    for t in TRADEMARKS:
        if t in low:
            return t
    return ""


def suggest_negatives(search_terms: list[dict], min_cost: float = 0.0) -> list[dict]:
    """Search terms (dicts with term, cost, clicks, conversions) that a negative should stop: the ones
    the negative list already names, and the ones that spent with no conversion and carry a buyer,
    renter or job word. Each suggestion says why; nothing is added without a person's release."""
    out = []
    buyerish = re.compile(r"\b(for sale|buy (a|my first)|rent|rental listings|jobs?|hiring|course|class|how to (buy|invest|wholesale|flip))\b")
    for t in search_terms:
        term = str(t.get("term") or t.get("search_term") or "")
        hit = negative_hit(term)
        cost = float(t.get("cost") or 0)
        conv = float(t.get("conversions") or 0)
        if hit:
            out.append({"term": term, "negative": hit, "why": "matches the negative list", "cost": cost})
        elif conv == 0 and cost >= min_cost and buyerish.search(term.lower()):
            out.append({"term": term, "negative": term, "why": "spent $%.2f with no lead and reads like a buyer or job search" % cost,
                        "cost": cost})
    return sorted(out, key=lambda d: -d["cost"])
