"""Default ad copy for a company that buys houses: Google responsive search ads per ad group and Meta
primary texts and headlines per angle, every line already held to the platform rules and the seller copy
rules.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

Why a bank and not only a model: a plan must work with no model key, and the lines that go into a Google
Ads Editor file must pass every check before a person sees them. A model draft (inbound/drafts.py) may add
lines; these are the floor. Every line passes compliance.check for its channel with no BLOCK, and every
Google set passes adsexport.check_rsa once {City} is filled (problems() proves it for a short and a long
place name, and tests/test_inbound_ads.py runs it).

What the copy says and never says:
  * It talks about the house and the offer: as-is, no repairs, no showings, no agent fees, the closing date
    the seller picks, a local buyer they can meet, any condition.
  * It never says the reader is in a hard situation, never names a list, never promises to stop a
    foreclosure, never claims a price, and never states a number the business has not given (no "close in
    7 days", no "500 houses bought"): a number belongs to the owner's facts, not to a template.
  * A Google ad group for a situation may echo the search in neutral words ("Sell an Inherited House"); such
    a line carries a warning for a person to read. The co-owned and date groups echo nothing. Meta copy never
    names a situation at all, because Meta's personal attributes policy forbids saying or implying the reader
    is in one.
  * One situation group per seller avatar (inbound/avatars.py). On Meta an avatar's micro setup runs a version
    of a base angle (meta_avatar_version): the avatar's callout as the first sentence, the base body after it,
    the base headlines; the callout plus one visual is all that changes.
Placeholders: {City} (a city or the county), {County}, {State} on Google; {Area} on Meta ("Knox County").
"""
from __future__ import annotations

import re

from . import adsexport, compliance, textrules

HEADLINE_MAX, DESC_MAX = adsexport.HEADLINE_MAX, adsexport.DESC_MAX
META_HEADLINE_MAX = 40
LONG_PLACE = "Mountain Home Village"      # a long place name the Google sets are checked against

# ---------------------------------------------------------------------- Google responsive search ads
# Every group gets its own lines first (so a cut to 15 keeps them), then the common ones.
COMMON_HEADLINES = [
    "We Buy Houses in {City}",
    "Sell Your House As-Is",
    "No Repairs, No Cleaning",
    "Pick Your Closing Date",
    "A Local Home Buyer",
    "No Agent Fees or Showings",
    "Get a Fair Cash Offer",
    "Tell Us About Your House",
    "Any Condition Is Fine",
    "Simple Three-Step Sale",
    "Sell Without the Hassle",
    "Local Buyer You Can Meet",
]
COMMON_DESCRIPTIONS = [
    "Sell your house as-is. No repairs, no cleaning, no agent fees. You pick the closing date.",
    "We buy houses in {City}. Tell us about the house and get an offer you can think over.",
    "An offer costs nothing and you do not have to take it. We work around your timeline.",
    "No showings or open houses. We buy houses in any condition and you choose when to close.",
]
# Shorter stand-ins for a description whose place makes it too long for 90 characters.
SHORT_DESCRIPTIONS = [
    "A local home buyer. Tell us about the house and get a cash offer you can think over.",
]
# The date group (and its page) says plainly what the company is not; nothing promises to stop or delay a sale.
NOT_A_LENDER = "We buy houses. We are not a lender, a law firm or a loan modification service."
GOOGLE_GROUPS: dict[str, dict] = {
    "core": {"headlines": ["Cash Home Buyer in {City}", "A Company That Buys Houses", "Sell Your House for Cash"],
             "descriptions": [], "path1": "sell", "path2": "cash-offer"},
    "speed": {"headlines": ["Sell Your House Fast", "Close on Your Timeline", "Sell Fast Without Listing"],
              "descriptions": ["Pick a closing date that works, next week or next month. No listing or waiting on a buyer."],
              "path1": "sell", "path2": "fast"},
    "as_is": {"headlines": ["Sell a House That Needs Work", "No Repairs Needed", "Sell It Just as It Is"],
              "descriptions": ["Leave the repairs to us. We buy houses that need work, from a new roof to a full redo."],
              "path1": "sell", "path2": "as-is"},
    "no_agent": {"headlines": ["Sell Without an Agent", "Skip the Listing", "No Commissions to Pay"],
                 "descriptions": ["Sell direct to a local buyer. No listing, no showings and no commission to an agent."],
                 "path1": "sell", "path2": "no-agent"},
    "valuation": {"headlines": ["What Is Your House Worth?", "Get a Cash Offer Estimate", "See What We Would Offer"],
                  "descriptions": ["Tell us about the house and see what a cash buyer would offer. A number costs nothing."],
                  "path1": "offer", "path2": "estimate"},
    # Situation groups (one per seller avatar, inbound/avatars.py): one neutral echo of the search at most (a
    # warning a person reads), the rest the house and the offer. The co-owned and date (foreclosure) groups
    # echo nothing: the safest line names neither, and the date group says the company is not a lender.
    "situation_inherited": {"headlines": ["Sell an Inherited House", "Sell a Family House As-Is"],
                            "descriptions": [], "path1": "sell", "path2": "as-is"},
    "situation_tenants": {"headlines": ["Sell a Rental With Tenants", "Sell a Rental House As-Is"],
                          "descriptions": ["We buy rental houses with tenants in place, as-is. No repairs and no showings to arrange."],
                          "path1": "sell", "path2": "rental"},
    "situation_coowned": {"headlines": ["Sell Your House on Your Terms", "A Simple, Private Sale"],
                          "descriptions": [], "path1": "sell", "path2": "simple"},
    "situation_relocation": {"headlines": ["Sell Before You Move", "Moving Soon? Sell As-Is"],
                             "descriptions": ["Moving away? Sell the house as-is and close on the date that fits your move."],
                             "path1": "sell", "path2": "moving"},
    "situation_foreclosure": {"headlines": ["Sell Your House on Your Terms", "A Simple, Private Sale"],
                              "descriptions": [NOT_A_LENDER], "path1": "sell", "path2": "as-is"},
    "situation_condition": {"headlines": ["Sell a House That Needs Work", "Big Repairs? Sell As-Is"],
                            "descriptions": ["Leave the repairs to us. We buy houses that need work, from a new roof to a full redo."],
                            "path1": "sell", "path2": "as-is"},
    "situation_vacant": {"headlines": ["Sell an Empty House As-Is", "Sell a House Nobody Lives In"],
                         "descriptions": [], "path1": "sell", "path2": "as-is"},
    "default": {"headlines": [], "descriptions": [], "path1": "sell", "path2": "cash-offer"},
}

# ---------------------------------------------------------------------- Meta angles
# Six angles about the house and the offer, never about the person. Each carries two primary texts (the
# first sentence is the hook shown before "See more"), two headlines of 40 characters or fewer, and a
# description. The disqualifier line filters at the click (a listed house is not a lead for this offer).
DISQUALIFIER = "If your house is already listed with an agent, this is not for you."
META_ANGLES: dict[str, dict] = {
    "as_is": {
        "name": "Sell it as it is",
        "says": "The house as it stands: no repairs, no cleaning, no showings.",
        "primary": [
            "We buy houses in {Area} as they are. No repairs, no cleaning and no showings. Tell us about the house "
            "and we will make you a cash offer you can think over.",
            "Thinking about selling but not about fixing it up first? We buy houses in {Area} just as they are, and "
            "you pick the day you close.",
        ],
        "headlines": ["Sell your house as-is", "No repairs, no showings"],
        "description": "A local home buyer",
        "keywords": ["as-is", "as is", "repair", "fix", "clean", "showing"],
    },
    "closing_date": {
        "name": "Pick your closing date",
        "says": "Speed and certainty: the seller picks the day, no buyer's loan to wait on.",
        "primary": [
            "Pick the day you close. We buy houses in {Area} in any condition, and you choose a date that works, "
            "whether that is next week or in two months.",
            "No waiting on a buyer's loan and no open houses. We buy houses in {Area} directly, and the closing date "
            "is yours to pick.",
        ],
        "headlines": ["Close on the date you pick", "Sell on your timeline"],
        "description": "You choose the closing date",
        "keywords": ["fast", "quick", "speed", "date", "timeline", "close", "closing", "soon"],
    },
    "local": {
        "name": "A local buyer you can meet",
        "says": "Trust: local people, a face, straight answers.",
        "primary": [
            "We are a local home buyer in {Area}. Meet us at the house, ask anything, and get a straight answer "
            "about what we can offer and when we can close.",
            "When you sell to us, you deal with the same local people from the first call to the closing table. We "
            "buy houses all over {Area}.",
        ],
        "headlines": ["A local buyer you can meet", "Local people, plain answers"],
        "description": "Local, and easy to reach",
        "keywords": ["local", "trust", "meet", "family", "neighbor", "people"],
    },
    "no_agent": {
        "name": "No agent, no showings",
        "says": "The comparison with listing: no commission, no showings, no open houses.",
        "primary": [
            "Selling without an agent means no listing, no showings and no commission. We buy houses in {Area} "
            "directly, as-is, on your timeline.",
            "Not ready to list with an agent? We buy houses in {Area} directly. You get a cash offer, and there are "
            "no fees or showings.",
        ],
        "headlines": ["No agent, no showings", "Sell direct to a local buyer"],
        "description": "No commission to pay",
        "keywords": ["agent", "realtor", "listing", "list", "commission", "fee"],
    },
    "condition": {
        "name": "Any condition",
        "says": "The house's condition, never the owner's: old roof, dated kitchen, big repairs.",
        "primary": [
            "Old roof, dated kitchen, a basement that leaks? We buy houses in {Area} in any condition, so you do not "
            "have to fix a thing before you sell.",
            "Some houses need more work than anyone wants to take on. We buy them in {Area} as they are, big "
            "repairs and all.",
        ],
        "headlines": ["We buy houses in any condition", "Big repairs? Sell as-is"],
        "description": "Any condition, as-is",
        "keywords": ["condition", "roof", "foundation", "damage", "work", "old", "ugly", "needs"],
    },
    "tenants": {
        "name": "A rental with tenants",
        "says": "A rental sold with its tenants in place, no turnover to wait out.",
        "primary": [
            "Own a rental house with tenants in it? We buy rentals in {Area} as they are, so you can sell without "
            "waiting for a lease to end.",
            "Selling a rental can mean months of turnover and repairs. We buy rental houses in {Area} as-is, tenants "
            "and all.",
        ],
        "headlines": ["Sell a rental with tenants", "Sell your rental as-is"],
        "description": "Rentals bought as they are",
        "keywords": ["rental", "tenant", "landlord", "lease", "renter", "investment"],
    },
}
META_ORDER = ["as_is", "closing_date", "local", "no_agent", "condition", "tenants"]
CTA = {"primary": "LEARN_MORE", "alternative": "GET_QUOTE"}

# Words that map an angle someone typed in Slack to a Google ad group.
GROUP_WORDS = {
    "speed": ["fast", "quick", "speed", "soon", "timeline", "date"],
    "as_is": ["as-is", "as is", "repair", "condition", "fix", "work", "roof"],
    # No "fsbo" or "by owner": an expired listing or a house for sale by its owner is left out on purpose
    # (avatars.DROPPED_WHY), so those words map to no group.
    "no_agent": ["agent", "realtor", "listing", "commission"],
    "valuation": ["worth", "value", "estimate", "how much"],
    "situation_inherited": ["inherit", "estate", "probate", "parents", "family house", "death", "deceased",
                            "passed away", "executor", "heir"],
    "situation_tenants": ["rental", "tenant", "landlord", "lease"],
    "situation_coowned": ["divorce", "separat", "co-own", "coown", "jointly", "sibling"],
    "situation_relocation": ["move", "moving", "relocat", "transfer"],
    "situation_foreclosure": ["foreclos", "behind", "auction"],
    "situation_vacant": ["vacant", "empty", "nobody lives"],
    "core": ["cash", "we buy", "buyer", "sell"],
}


# ---------------------------------------------------------------------- filling and checking
def place_of(profile: dict) -> tuple[str, str, str]:
    area = (profile or {}).get("service_area") or {}
    cities = [c for c in area.get("cities") or [] if c]
    counties = [c for c in area.get("counties") or [] if c]
    county = counties[0] if counties else ""
    if county and not county.lower().endswith("county"):
        county = "%s County" % county
    return (cities[0] if cities else county), county, str(area.get("state") or "")


def area_of(profile: dict) -> str:
    """How a Meta ad names the place: the first county ("Knox County"), else the first city."""
    city, county, _ = place_of(profile)
    return county or city


def fill(text: str, place: str = "", county: str = "", state: str = "", area: str = "") -> str:
    out = adsexport.fill(text, place, county, state)
    return out.replace("{Area}", area or county or place).strip()


def _fits(text: str, limit: int) -> bool:
    return textrules.length(text) <= limit and not re.search(r"\{\w+\}", text)


GROUP_ALIASES = {"situation_divorce": "situation_coowned"}      # round 1's name for the co-owned group


def rsa_for(group: str, place: str = "", county: str = "", state: str = "") -> dict:
    """One ad group's responsive search ad with the place filled in: up to 15 headlines and 4 descriptions,
    a line that runs past the limit once the place is in is left out (never cut mid-word), duplicates out."""
    g = GOOGLE_GROUPS.get(GROUP_ALIASES.get(group, group)) or GOOGLE_GROUPS["default"]
    heads, seen = [], set()
    for h in list(g["headlines"]) + COMMON_HEADLINES:
        t = fill(h, place or county, county, state)
        if _fits(t, HEADLINE_MAX) and t.lower() not in seen:
            heads.append(t)
            seen.add(t.lower())
    descs = []
    for d in list(g["descriptions"]) + COMMON_DESCRIPTIONS + SHORT_DESCRIPTIONS:
        t = fill(d, place or county, county, state)
        if _fits(t, DESC_MAX) and t not in descs:
            descs.append(t)
    return {"headlines": heads[:15], "descriptions": descs[:4], "path1": g["path1"], "path2": g["path2"]}


def google_ads(profile: dict, groups=None) -> dict[str, dict]:
    """ad group -> its responsive search ad, for every group in `groups` (the keyword universe's group
    names) plus 'default'. Feed it straight to adsexport.campaign_plans (or campaign_plan for one campaign)."""
    place, county, state = place_of(profile)
    names = list(groups or GOOGLE_GROUPS)
    out = {n: rsa_for(n if n in GOOGLE_GROUPS else "default", place, county, state) for n in names}
    out["default"] = rsa_for("default", place, county, state)
    return out


def meta_angle(angle: str, area: str, *, disqualifier: bool = True) -> dict:
    """One Meta angle with the place filled in. primary[0] carries the disqualifier line when asked."""
    a = META_ANGLES[angle]
    prim = [fill(p, area=area) for p in a["primary"]]
    if disqualifier and prim:
        prim[0] = "%s %s" % (prim[0], DISQUALIFIER)
    return {"angle": angle, "name": a["name"], "says": a["says"], "primary": prim,
            "headlines": [fill(h, area=area) for h in a["headlines"]], "description": fill(a["description"], area=area),
            "cta": CTA["primary"]}


def meta_angles(profile: dict, order=None) -> list[dict]:
    area = area_of(profile) or "your area"
    return [meta_angle(a, area) for a in (order or META_ORDER)]


# A base angle that already speaks to one avatar: another avatar's version of it would contradict itself (a
# rental pitch with an inherited house callout), so that version carries the avatar's own lines instead.
BASE_TIED = {"tenants": "landlord"}


def _with_callout(callout: str, text: str) -> str:
    """The callout as the first sentence: it replaces a base text's opening question, or goes in front of a
    base text that opens with a statement."""
    first = hook(text)
    rest = text[len(first):].strip() if first.endswith("?") else text.strip()
    return ("%s %s" % (callout, rest)).strip()


def meta_avatar_version(base_angle: str, avatar_id: str, area: str, *, disqualifier: bool = True,
                        use_review_hook: bool = False) -> dict:
    """One Meta ad for one micro setup: the base angle with the avatar's callout as its first sentence, the base
    body after it, and the base headlines (unless the base speaks to another avatar, BASE_TIED). The version
    rule: the callout (the first line and the first five seconds of the video) plus one visual change, nothing
    else. GENERAL or an empty id is the control: the base angle as it is, with no callout."""
    from . import avatars
    area = area or "your area"
    base = meta_angle(base_angle, area, disqualifier=disqualifier)
    out = dict(base, base_name=base["name"])
    aid = str(avatar_id or "").strip().lower()
    if aid not in avatars.AVATARS:
        return dict(out, avatar=avatars.GENERAL, avatar_name="General", hook=hook(base["primary"][0]) if base["primary"] else "",
                    visual="the base creative, with no callout", review=False, control=True, note="")
    a = avatars.AVATARS[aid]
    callout, review = avatars.callout(aid, area, use_review_hook=use_review_hook)
    tied = BASE_TIED.get(base_angle)
    note = ""
    if tied and tied != aid:
        own = avatars.meta_copy(aid, area, use_review_hook=use_review_hook, disqualifier=disqualifier)
        prim, heads, desc = own["primary"], own["headlines"], own["description"]
        note = ("the '%s' base speaks to %s, so this version carries the avatar's own lines"
                % (base["name"], avatars.name_of(tied).lower()))
    else:
        prim = [_with_callout(callout, fill(p, area=area)) for p in META_ANGLES[base_angle]["primary"]]
        if disqualifier and prim:
            prim[0] = "%s %s" % (prim[0], DISQUALIFIER)
        heads, desc = list(base["headlines"]), base["description"]
    return dict(out, avatar=aid, avatar_name=a["name"], hook=callout, visual=a["meta"]["visual"], review=review,
                control=False, primary=prim, headlines=heads, description=desc, note=note)


def hook(text: str) -> str:
    """The first sentence: what shows before "See more" on Meta."""
    m = re.match(r"(.+?[.?!])(\s|$)", (text or "").strip())
    return m.group(1) if m else (text or "").strip()


def meta_findings(line: str, kind: str = "primary") -> list:
    """compliance findings for one Meta line (kind primary or headline), in the Housing category."""
    if kind == "headline":
        return compliance.check(line, "meta_headline", extra={"in_housing_category": True})
    return compliance.check(line, "meta_ad", extra={"in_housing_category": True, "hook": hook(line)})


def nearest(angle_text: str, channel: str = "google") -> str:
    """The bank entry closest to an angle someone typed: a Google ad group or a Meta angle."""
    t = (angle_text or "").lower()
    if channel == "meta":
        best, score = "as_is", 0
        for name, a in META_ANGLES.items():
            s = sum(1 for k in a["keywords"] if k in t) + (2 if name.replace("_", " ") in t else 0)
            if s > score:
                best, score = name, s
        return best
    for name, words in GROUP_WORDS.items():
        if any(w in t for w in words):
            return name
    return "core"


def problems(places=None) -> list[str]:
    """Every default line checked: each Google set against check_rsa and compliance (google_ad) with a short
    and a long place filled in, each Meta line against compliance (meta_ad, meta_headline). Empty means the
    bank is clean; a BLOCK anywhere is a problem, and so is a Google WARN outside the situation groups."""
    out: list[str] = []
    for place in places or ("Knoxville", LONG_PLACE):
        for group in GOOGLE_GROUPS:
            ad = rsa_for(group, place, "Knox County", "TN")
            for p in adsexport.check_rsa(ad["headlines"], ad["descriptions"], ad["path1"], ad["path2"]):
                out.append("google %s (%s): %s" % (group, place, p))
            if len(ad["headlines"]) < 8:
                out.append("google %s (%s): only %d headlines fit" % (group, place, len(ad["headlines"])))
            for line in ad["headlines"] + ad["descriptions"]:
                for f in compliance.check(line, "google_ad"):
                    if f.severity == compliance.BLOCK or not group.startswith("situation_"):
                        out.append("google %s: %s ('%s')" % (group, f, line))
                if group in ECHO_NOTHING and compliance.LIST_WORDS.search(line):
                    out.append("google %s echoes the situation; this group echoes nothing ('%s')" % (group, line))
    for name in META_ANGLES:
        a = meta_angle(name, "Knox County")
        for line in a["primary"]:
            out += ["meta %s primary: %s ('%s')" % (name, f, line) for f in meta_findings(line)]
        for line in a["headlines"]:
            out += ["meta %s headline: %s ('%s')" % (name, f, line) for f in meta_findings(line, "headline")]
            if textrules.length(line) > META_HEADLINE_MAX:
                out.append("meta %s headline over %d characters: '%s'" % (name, META_HEADLINE_MAX, line))
        out += ["meta %s description: %s" % (name, f) for f in meta_findings(a["description"], "headline")]
    out += _version_problems()
    return out


ECHO_NOTHING = ("situation_coowned", "situation_foreclosure")     # sensitive groups: no line names the situation


def _version_problems() -> list[str]:
    """Every avatar's version of every base angle, checked like the bank's own lines (a version whose callout a
    person reads first is held to BLOCK only)."""
    try:
        from . import avatars
    except ImportError:          # a skill that carries the bank without the avatars
        return []
    out: list[str] = []
    for aid in avatars.ORDER:
        for name in META_ORDER:
            v = meta_avatar_version(name, aid, "Knox County")
            if len(v["hook"]) > compliance.LIMITS["meta_hook"]:
                out.append("meta %s/%s callout over 125 characters" % (name, aid))
            for line in v["primary"]:
                fs = meta_findings(line)
                fs = compliance.blocking(fs) if v["review"] else fs
                out += ["meta %s/%s primary: %s ('%s')" % (name, aid, f, line[:80]) for f in fs]
                if not line.startswith(v["hook"]) and not v["note"]:
                    out.append("meta %s/%s primary does not open with the callout" % (name, aid))
            for line in v["headlines"] + [v["description"]]:
                out += ["meta %s/%s headline: %s ('%s')" % (name, aid, f, line) for f in meta_findings(line, "headline")]
                if textrules.length(line) > META_HEADLINE_MAX:
                    out.append("meta %s/%s headline over %d characters: '%s'" % (name, aid, META_HEADLINE_MAX, line))
    return out
