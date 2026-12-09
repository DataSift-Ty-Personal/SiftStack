"""A Meta (Facebook and Instagram) campaign for seller leads, built from micro setups, as a spec a person builds
from or a builder creates paused: the Housing special ad category, the targeting the category still allows,
one micro setup per seller avatar, a lead form with the address first and the consent words, the ladder a
winner climbs, and the judging rules as data.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

The structure, in plain mechanics:
  * One campaign for sellers, budgets on the ad sets (no campaign budget), lowest cost bidding, PAUSED.
  * A micro setup is one ad set at MICRO_DAILY ($50) a day holding one creative. The creative is the
    targeting: it names one group of sellers (a seller avatar, inbound/avatars.py) by the house and what they
    are doing with it, in the first line of the text and the first five seconds of the video.
  * Each ad set excludes the people who watched three seconds of its own video in the last 365 days, so a
    person sees each angle once and the next reason to sell comes from another ad set. A still image is
    turned into a short video so the exclusion works on it too. Never the Audience Network.
  * The monthly budget buys whole micro setups (micro_ad_sets). The slots fill in the avatars' launch order
    (avatars.ranked, from the market's investor purchases when a seller seed has been run); with three or
    more live slots one runs the base angle with no callout, as the control. The rest wait on the bench.
  * A version changes the callout and one visual element, nothing else, and is built on the winning ad (the
    lowest cost per qualified lead once judged). Run each ad from a page post, so the proof stacks on one
    public post; the face in the ad is the face on the page; a real person films every version.
  * Judge after about 7 days or 3 target costs per qualified lead, never inside 72 hours or before one target
    is spent; daily calls on a rolling 3 days, weekly calls on 7 days and lifetime. A winner climbs the
    LADDER ($50, $100, $150, $200, then STEP_PCT a day to the cap) where it sits; a loser steps back a rung
    before it is paused; one change per ad set per day; a winner is never moved (moving resets learning).

Housing: Meta treats an ad from a company that buys houses as Housing. The category is declared on the
campaign, and it removes age and gender targeting, ZIP codes and small areas, small radii (15 miles at least),
location exclusions, detailed targeting exclusions and lookalike audiences. HOUSING_LIMITS holds those rules as
data with the day they were read; Meta changes them, so confirm in Ads Manager before launch. The copy itself
must never assert or imply the reader's situation (compliance.check, channel meta_ad).

Where the lead lands: an own page with address autocomplete and phone validation outlives an instant form
(in a scan of 13 cash home buyer advertisers, ads pointing to the company's own page ran far longer than
on-platform forms). The spec says which one it is built for and carries the form for when no page is ready.
"""
from __future__ import annotations

import math
import re

from . import adsexport, avatars as avatars_mod, compliance, copybank   # campaign() has an argument named avatars

HOUSING = "HOUSING"
VERIFIED = "2026-12-07"          # when these limits were read from Meta's published rules
HOUSING_LIMITS = {
    "special_ad_categories": [HOUSING],
    "special_ad_category_country": ["US"],
    "age": {"min": 18, "max": 65, "editable": False,
            "says": "Age is fixed at 18 to 65 and older; it cannot be narrowed."},
    "gender": {"editable": False, "says": "All genders; gender cannot be targeted."},
    "zip_codes": {"allowed": False,
                  "says": "No ZIP code, neighborhood or small-area targeting (collecting a ZIP on a form is fine)."},
    "min_radius_miles": 15,
    "location_exclusions": {"allowed": False, "says": "No location may be excluded."},
    "locations": "A city, a county or a pin with at least a 15 mile radius around it.",
    "detailed_targeting": {"allowed": "limited",
                           "says": "Most interests and behaviors are gone, there are no detailed targeting exclusions, "
                                   "and nothing on age, money, family or life events."},
    "lookalikes": {"allowed": False,
                   "says": "No lookalike audiences (unavailable for housing ads). Special Ad Audiences ended in 2022 "
                           "with no replacement, and saved audiences were removed."},
    "custom_audiences": {"allowed": True,
                         "says": "Custom audiences may be included or excluded. Meta shows whether a customer list is "
                                 "eligible (is_eligible_for_sac_campaigns); a list whose membership reveals a death or "
                                 "money trouble never becomes an audience."},
    "advantage_audience": {"allowed": True,
                           "says": "Advantage+ audience is supported; whether a custom audience may be added as an "
                                   "audience suggestion is not stated, so confirm in Ads Manager."},
    "verified": VERIFIED,
    "verify_before_launch": True,
}
OBJECTIVE = "OUTCOME_LEADS"
CTA = copybank.CTA
MICRO_DAILY = 50.0                       # one micro setup: one ad set at $50 a day
LADDER = (50.0, 100.0, 150.0, 200.0)     # then STEP_PCT a day up to the cap
STEP_PCT = 20
AD_SET_CAP_DAILY = 250.0                 # a county rarely absorbs more per ad set; profile ads.meta_ad_set_max_daily
LEARNING_FLOOR = MICRO_DAILY             # kept so old imports work; it now means the micro unit
DEFAULT_FLOOR = MICRO_DAILY              # kept for the skill's command line (--floor): the micro daily
DAYS_IN_MONTH = 30.4
PUBLISHER_PLATFORMS = ["facebook", "instagram"]          # never the Audience Network: it spent and sold nothing
POSITIONS = {"facebook_positions": ["feed", "video_feeds", "story", "facebook_reels"],
             "instagram_positions": ["stream", "story", "reels"]}
ATTRIBUTION = [{"event_type": "CLICK_THROUGH", "window_days": 7}, {"event_type": "VIEW_THROUGH", "window_days": 1}]
CREATIVE = {
    "formats": ["9:16 video (1080 x 1920)", "4:5 video (1080 x 1350), the center crop of the 9:16 frame"],
    "captions": "Burned in. About 8 in 10 people watch with the sound off.",
    "callout": "The first line of the text and the first five seconds of the video name the avatar's group, by the "
               "house and what they are doing with it, spoken and on screen.",
    "opening": "A real face, a hard cut at frame one, no title card.",
    "safe_zones": "Keep the top 14% and the bottom 20% of the frame clear of text.",
    "real_over_drawn": "Real houses and a local face beat drawn graphics. A real person films every version: no AI "
                       "presenter, no clone, no spoken URL.",
    "versions": "A version changes the callout and one visual element, nothing else, built on the winning ad.",
    "advantage_creative": "Off: every automatic enhancement opted out (relevant comments may stay on).",
    "length": "30 to 90 seconds plus a 15 second cut; say 'tap below' instead of a web address.",
}
CHECKLIST = [
    "Tracking works before any spend: a test lead shows in the CRM, in Meta's Test Events (browser and server "
    "deduplicated) and in the lead source report.",
    "The page or form matches the ad's promise, and the consent words sit beside the phone field.",
    "The page says the same thing the ad's first line says (each ad's link carries a=<avatar>, which picks it).",
    "The campaign declares the Housing special ad category.",
    "Every line passes the seller copy rules (no situation, no price, no rescue, no deadline).",
    "Search all copy for dashes and dates; evergreen copy carries no date.",
    "Post first: run each ad from a page post, so comments and reactions stack on one public post.",
    "The face in the ad is the face on the page.",
    "A real person films every version; no AI presenter or clone.",
    "One change per ad set per day: a budget step or a new callout, never both.",
    "Publish PAUSED and preview on a phone with the sound off.",
    "A person turns the campaign on, and a person changes budgets.",
]

# The judging rules, as data the watch stage and a person read the same way (cost per QUALIFIED lead, from the
# CRM, against the profile's ads.target_cpl). The seller numbers are deliberately slower than ticket numbers.
RULES = {
    "wait_hours": 72,                 # never judge an ad set inside its first 72 hours...
    "judge_after_target_x": 1.0,      # ...or before it has spent one target cost per lead
    "judge_days": 7,                  # judged after about 7 days...
    "judge_target_x": 3.0,            # ...or 3 target costs per lead spent
    "kill_after_target_x": 3.0,       # 3 targets spent over 7 days with no qualified lead, on the first rung: pause
    "step_back_cpl_target_x": 1.5,    # judged, the last 3 days at 1.5 targets a lead or more: step back a rung
    "step_back_spend_target_x": 1.5,  # ...or no qualified lead on 1.5 targets of spend in the last 3 days
    "rotate_ratio": 2.5,              # judged, 2.5 times the best ad set's cost per lead: rotate it out
    "min_link_ctr_pct": 0.7,          # a link click rate under 0.7% after 2,000 impressions: the callout is weak
    "min_impressions": 2000,
    "max_weekly_frequency": 3.0,      # each person seeing it more than 3 times a week: a new first few seconds
    "step_up_cpl_target_x": 0.8,      # the last 3 days at 80% of target or better...
    "step_up_min_leads_3d": 2,        # ...on 2 or more qualified leads, or
    "step_up_7d_cpl_target_x": 1.0,   # the last 7 days at the target or better...
    "step_up_min_leads_7d": 3,        # ...on 3 or more: up one rung
    "scale_step_pct": STEP_PCT,       # past the last fixed rung, 20% a day
    "ladder": LADDER,
    "first_rung": MICRO_DAILY,
    "cap_daily": AD_SET_CAP_DAILY,
    "min_hours_between_changes": 24,  # one change per ad set per day
    "refresh_days": (14, 28),         # a winner gets a new opening on the same body every 2 to 4 weeks
    "one_change_per_day": True,
    "never_move_winners": True,
}
RULE_WORDS = [
    "Each micro setup is one ad set at $50 a day with one creative, its callout in the first line and the first five "
    "seconds.",
    "Never judge an ad set inside 72 hours, or before it has spent one target cost per qualified lead.",
    "Judge after about 7 days or 3 target costs per qualified lead, on qualified leads from the CRM, not Meta's lead "
    "count alone. Daily calls use the last 3 days, weekly calls the last 7 days and lifetime; never one day or one "
    "lead.",
    "Step up a rung ($50, $100, $150, $200, then 20% a day to the cap) when the last 3 days cost 80% of the target or "
    "less on 2 or more qualified leads, or the last 7 days cost the target or less on 3 or more.",
    "Step back a rung before pausing: the last 3 days at 1.5 times the target or more, or no qualified lead on 1.5 "
    "targets of spend.",
    "Pause only from the first rung: 3 target costs spent over 7 days with no qualified lead.",
    "Once judged, an ad set whose cost per qualified lead is 2.5 times the best one's is rotated out for the next "
    "avatar on the bench.",
    "A link click rate under 0.7% after 2,000 impressions means the callout is not landing: re-cut the first line "
    "and the first five seconds.",
    "Each person seeing an ad more than 3 times a week: a new first few seconds on the same body.",
    "One change per ad set per day, and a winner is never moved to another campaign (moving resets learning).",
    "A new version changes the callout and one visual element, nothing else, and is built on the winning ad.",
]

CONSENT_TEXT = ("By submitting, you agree that {business} may call and text you at the number you gave, including "
                "by automated means, about selling your house. Consent is not a condition of any sale. Message and "
                "data rates may apply. Reply stop to opt out.")
FORM_NEVER = re.compile(r"\b(mortgage|payments?|income|age|how old|married|marital|spouse|divorc\w*)\b", re.I)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:40] or "x"


def _num(value) -> float | None:
    """A number from a stat (a float, an int or a string like "$1,200" or "0.7%"), or None when there is none."""
    if value is None or isinstance(value, bool):
        return None
    try:
        f = float(str(value).replace("$", "").replace(",", "").replace("%", "").strip()) if isinstance(value, str) \
            else float(value)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _money(v: float) -> str:
    return "$%s" % "{:,.0f}".format(v)


# ---------------------------------------------------------------------- the micro unit and the ladder
def micro_daily(profile: dict | None = None) -> float:
    """One micro setup's daily budget: the profile's ads.meta_micro_daily, else MICRO_DAILY."""
    v = _num(((profile or {}).get("ads") or {}).get("meta_micro_daily"))
    return float(v) if v and v > 0 else MICRO_DAILY


def ad_set_cap(profile: dict | None = None) -> float:
    """The most one ad set climbs to a day: the profile's ads.meta_ad_set_max_daily, else AD_SET_CAP_DAILY."""
    v = _num(((profile or {}).get("ads") or {}).get("meta_ad_set_max_daily"))
    return float(v) if v and v > 0 else AD_SET_CAP_DAILY


def micro_ad_sets(monthly: float, daily: float = MICRO_DAILY) -> int:
    """How many whole micro setups a monthly budget carries: floor(monthly / (daily x 30.4)); 0 under one."""
    m, d = _num(monthly) or 0.0, _num(daily) or 0.0
    if m <= 0 or d <= 0:
        return 0
    return int(math.floor(m / (d * DAYS_IN_MONTH) + 1e-9))


def next_rung(current_daily: float, cap: float = AD_SET_CAP_DAILY) -> float:
    """The next rung up: the next fixed rung ($50, $100, $150, $200), then STEP_PCT more a day, never past the
    cap. At or past the cap it stays where it is."""
    cur = max(0.0, _num(current_daily) or 0.0)
    top = _num(cap) or AD_SET_CAP_DAILY
    if cur >= top - 0.005:
        return round(cur, 2)
    for rung in LADDER:
        if cur < rung - 0.005:
            return round(min(rung, top), 2)
    return round(min(cur * (1 + STEP_PCT / 100.0), top), 2)


def prev_rung(current_daily: float) -> float:
    """The rung below: 0.0 means pause (it is already on the first rung)."""
    cur = _num(current_daily) or 0.0
    if cur <= LADDER[0] + 0.005:
        return 0.0
    if cur <= LADDER[-1] + 0.005:
        lower = [r for r in LADDER if r < cur - 0.005]
        return lower[-1] if lower else 0.0
    return round(max(cur / (1 + STEP_PCT / 100.0), LADDER[-1]), 2)


def ladder_words(cap: float = AD_SET_CAP_DAILY) -> str:
    """The ladder in words: "$50 a day, then $100, $150 and $200, then 20% a day to $250"."""
    rest = [_money(r) for r in LADDER[1:]]
    steps = (", ".join(rest[:-1]) + " and " + rest[-1]) if len(rest) > 1 else "".join(rest)
    return "%s a day, then %s, then %d%% a day to %s" % (_money(LADDER[0]), steps, STEP_PCT, _money(cap))


def budget_split(monthly: float, n_angles: int = 8, floor: float = DEFAULT_FLOOR, max_ad_sets: int = 8) -> dict:
    """How a monthly budget becomes micro setups: one live ad set per whole micro unit (floor is the micro daily;
    the name stays for the skill's command line), at least one, the rest of the avatars on the bench."""
    monthly = max(0.0, _num(monthly) or 0.0)
    unit = _num(floor) or MICRO_DAILY
    daily = monthly / DAYS_IN_MONTH
    units = micro_ad_sets(monthly, unit)
    n = max(1, min(int(max_ad_sets or 1), int(n_angles or 1), units))
    headroom = round(daily - n * unit, 2)
    note = "%d micro setup%s at %s a day%s (about %s a month)" % (n, "" if n == 1 else "s", _money(unit),
                                                                   "" if n == 1 else " each", _money(n * unit * DAYS_IN_MONTH))
    if units == 0:
        note += ("; %s a day is under one micro setup, so this one ad set spends about %s a month"
                 % (_money(daily), _money(unit * DAYS_IN_MONTH)))
    elif headroom >= 1:
        note += "; %s a day of headroom pays for stepping a winner up the ladder" % _money(headroom)
    return {"monthly": round(monthly, 2), "daily": round(daily, 2), "ad_sets": n, "per_ad_set_daily": round(unit, 2),
            "micro_daily": round(unit, 2), "micro_setups": units, "bench": max(0, int(n_angles or 0) - n),
            "floor": unit, "headroom_daily": headroom, "note": note}


# ---------------------------------------------------------------------- the lead form
def _counties(profile: dict) -> list[str]:
    area = (profile or {}).get("service_area") or {}
    out = []
    for c in area.get("counties") or []:
        c = str(c).strip()
        if c:
            out.append(c if c.lower().endswith("county") else "%s County" % c)
    return out


def lead_form(profile: dict) -> dict:
    """An instant form for when no page is ready: the address first, the county (somewhere else closes the form
    as a non-lead), four qualifying questions, then the person, with the consent words beside the phone, a
    privacy link and a thank-you that says what happens next. Higher intent, phone verification on. Never a
    question on the mortgage, payments, income, age or marital status."""
    b = (profile or {}).get("business") or {}
    name = b.get("name") or "the company"
    site = (b.get("site") or "").rstrip("/")
    counties = _counties(profile)
    where = " and ".join(counties) if counties else "our service area"
    return {
        "name": "Seller form, address first",
        "form_type": "higher intent (a review screen before the form is sent)",
        "higher_intent": True,
        "phone_verification": True,
        "intro": {"headline": "Get a cash offer on your house",
                  "body": "Tell us where the house is and a little about it. It takes a minute."},
        "questions": [
            # One short-answer question, not Meta's address fields: a form in a special ad category may not
            # collect some location fields, so the address is asked in the seller's own words and the intake
            # splits it (inbound/leadform.split_address).
            {"key": "street_address", "type": "CUSTOM", "label": "What is the address of the house? (street, city and ZIP)"},
            {"key": "county", "type": "CUSTOM", "label": "Which county is the house in?",
             "options": counties + ["Somewhere else"], "closes_on": ["Somewhere else"]},
            {"key": "condition", "type": "CUSTOM", "label": "What shape is the house in?",
             "options": ["Move-in ready", "Needs some work", "Needs a lot of work", "Not sure"]},
            {"key": "occupancy", "type": "CUSTOM", "label": "Who lives in the house now?",
             "options": ["I live there", "Tenants", "It's vacant", "A family member"]},
            {"key": "timeline", "type": "CUSTOM", "label": "When would you like to sell?",
             "options": ["As soon as I can", "In the next few months", "Just seeing my options"]},
            {"key": "owner", "type": "CUSTOM", "label": "Are you an owner of the house?",
             "options": ["Yes, I'm an owner", "I'm handling it for family or an estate", "No"]},
            {"key": "full_name", "type": "FULL_NAME"},
            {"key": "phone_number", "type": "PHONE"},
            {"key": "email", "type": "EMAIL"},
        ],
        "closing": {"answer": "Somewhere else", "headline": "Thanks for asking",
                    "body": "We buy houses in %s, so we can't make an offer on this one." % where},
        "consent": {"text": CONSENT_TEXT.format(business=name), "placement": "beside the phone field",
                    "checkbox": True, "required": False},
        "privacy_policy_url": ("%s/privacy" % site) if site else "",
        "thank_you": {"headline": "Thanks, we have the address",
                      "body": "We will call you shortly with a few questions about the house."},
        "never_ask": ["the mortgage", "payments", "income", "age", "marital status"],
    }


def _targeting(profile: dict, radius_mi: float) -> dict:
    b = (profile or {}).get("business") or {}
    area = (profile or {}).get("service_area") or {}
    center = area.get("center") or {}
    lat = center.get("lat") or b.get("lat")
    lng = center.get("lng") or b.get("lng")
    t: dict = {"age_min": 18, "age_max": 65, "publisher_platforms": list(PUBLISHER_PLATFORMS), **POSITIONS,
               "geo_locations": {"location_types": ["home", "recent"]}}
    if lat and lng:
        t["geo_locations"]["custom_locations"] = [{"latitude": float(lat), "longitude": float(lng),
                                                   "radius": float(radius_mi), "distance_unit": "mile"}]
    t["notes"] = ("Cities and counties may be added in Ads Manager instead of the pin (%s); never a ZIP code, and "
                  "no location excluded." % ", ".join((area.get("counties") or []) + (area.get("cities") or [])[:4])
                  if (area.get("counties") or area.get("cities")) else
                  "Add the service area in Ads Manager; never a ZIP code, and no location excluded.")
    return t


with_param = adsexport.with_param          # "https://example.com" + "a=inherited" -> "https://example.com/?a=inherited"


# ---------------------------------------------------------------------- the campaign
def campaign(profile: dict, monthly_budget: float, *, destination: str = "", avatars=None, base_angle: str = "as_is",
             sizing: dict | None = None, daily: float | None = None, max_ad_sets: int = 8, name: str = "",
             angles=None, floor: float | None = None) -> dict:
    """The whole campaign: settings, the live micro setups (one avatar version of the base angle each, filled
    in the avatars' launch order, a control at three or more live slots), the bench, the lead form, the budget,
    the ladder, the rules and the checklist. Every line of copy in it passes compliance; check() proves the
    structure. angles and floor are round 1's names: the first angle is the base, floor the micro daily."""
    profile = profile or {}
    b = profile.get("business") or {}
    ads = profile.get("ads") or {}
    area = profile.get("service_area") or {}
    site = (b.get("site") or "").rstrip("/")
    dest = destination or ("website" if site else "instant_form")
    notes: list[str] = []
    if angles and base_angle == "as_is":
        base_angle = list(angles)[0]
    if base_angle not in copybank.META_ANGLES:
        notes.append("There is no base angle '%s'; the plan uses 'as_is'." % base_angle)
        base_angle = "as_is"
    unit = _num(daily) or _num(floor) or micro_daily(profile)
    cap = ad_set_cap(profile)
    order = _order(avatars, sizing, notes)
    monthly = max(0.0, _num(monthly_budget) or 0.0)
    units = micro_ad_sets(monthly, unit)
    live_n = max(1, min(int(max_ad_sets or 1), units))
    control = live_n >= 3
    avatar_slots = min(live_n - (1 if control else 0), len(order))
    live_ids = order[:avatar_slots] + ([avatars_mod.GENERAL] if control else [])
    bench_ids = order[avatar_slots:]
    place = copybank.area_of(profile) or "the service area"
    cname = name or "Sellers | %s | Leads" % place
    radius = max(float(HOUSING_LIMITS["min_radius_miles"]), float(area.get("radius_miles") or 25))
    targeting = _targeting(profile, radius)
    shares = (sizing or {}).get("shares") if isinstance(sizing, dict) else None
    base_name = copybank.META_ANGLES[base_angle]["name"]
    ad_sets, bench = [], []
    for i, aid in enumerate(live_ids + bench_ids, start=1):
        aset = _ad_set(i, aid, base_angle, base_name, place, site, cname, unit, targeting, dest, ads)
        if isinstance(shares, dict) and aid in shares:
            aset["sizing_share"] = shares.get(aid)
        (ad_sets if i <= len(live_ids) else bench).append(aset)
    daily_total = monthly / DAYS_IN_MONTH
    spend = len(ad_sets) * unit
    headroom = round(daily_total - spend, 2)
    note = "%d micro setup%s live at %s a day%s (about %s a month)" % (
        len(ad_sets), "" if len(ad_sets) == 1 else "s", _money(unit), "" if len(ad_sets) == 1 else " each",
        _money(spend * DAYS_IN_MONTH))
    if headroom >= 1:
        note += "; %s a day of headroom pays for stepping a winner up the ladder" % _money(headroom)
    budget = {"monthly": round(monthly, 2), "daily": round(daily_total, 2), "ad_sets": len(ad_sets),
              "per_ad_set_daily": round(unit, 2), "micro_daily": round(unit, 2), "micro_setups": units,
              "bench": len(bench), "floor": unit, "headroom_daily": headroom, "cap_daily": cap, "note": note}
    spec = {
        "campaign": {"name": cname, "objective": OBJECTIVE, "status": "PAUSED", "buying_type": "AUCTION",
                     "special_ad_categories": [HOUSING], "special_ad_category_country": ["US"],
                     "is_adset_budget_sharing_enabled": False, "bid_strategy": "LOWEST_COST_WITHOUT_CAP"},
        "destination": dest,
        "base_angle": base_angle,
        "base_name": base_name,
        "order": list(order),
        "ranked_from": avatars_mod.rank_basis(sizing),
        "ad_sets": ad_sets,
        "bench": bench,
        "lead_form": lead_form(profile),
        "budget": budget,
        "ladder": {"rungs": list(LADDER), "step_pct": STEP_PCT, "cap_daily": cap, "first_rung": unit,
                   "words": ladder_words(cap)},
        "rules": dict(RULES, first_rung=unit, cap_daily=cap),
        "rule_words": list(RULE_WORDS),
        "limits": dict(HOUSING_LIMITS),
        "creative": dict(CREATIVE),
        "checklist": list(CHECKLIST),
        "film": [{"ad_set": a["name"], "avatar": a["avatar"], "callout": a["hook"], "visual": a["visual"], "live": live}
                 for live, group in ((True, ad_sets), (False, bench)) for a in group],
        "structure": ("Micro setups: one ad set per seller avatar at %s a day, one creative each, its callout in the "
                      "first line and the first five seconds. Each ad set excludes the people who watched 3 seconds of "
                      "its own video in the last 365 days, so a person sees each angle once. Budgets sit on the ad "
                      "sets. Winners climb the ladder where they sit; new avatars join as new ad sets; a winner is "
                      "never moved." % _money(unit)),
        "account": {"ad_account": ads.get("meta_ad_account") or "", "page_id": ads.get("meta_page_id") or "",
                    "pixel_id": ads.get("meta_pixel_id") or ""},
    }
    spec["problems"] = check(spec)
    missing = []
    if not ads.get("meta_ad_account"):
        missing.append("ads.meta_ad_account (the ad account the campaign is built in)")
    if not ads.get("meta_page_id"):
        missing.append("ads.meta_page_id (the Facebook page the ads run from)")
    if dest == "website" and not ads.get("meta_pixel_id"):
        missing.append("ads.meta_pixel_id (the pixel the own page fires Lead on)")
    if not site:
        missing.append("business.site (where the ads send people)")
    spec["missing"] = missing
    if 0 < daily_total < unit:
        notes.append("At about %s a day this budget carries no full micro setup (%s a day, about %s a month): the one "
                     "ad set below spends about %s a month, and on less it stays in Meta's learning phase longer. The "
                     "budget plan would put this money into Google search; build it only as a deliberate test."
                     % (_money(daily_total), _money(unit), _money(unit * DAYS_IN_MONTH), _money(unit * DAYS_IN_MONTH)))
    if avatar_slots < live_n - (1 if control else 0):
        notes.append("The budget carries %d micro setups but only %d avatar%s %s chosen; the rest is headroom."
                     % (live_n, len(order), "" if len(order) == 1 else "s", "was" if len(order) == 1 else "were"))
    spec["notes"] = notes
    return spec


def _order(chosen, sizing, notes: list) -> list[str]:
    order = avatars_mod.ranked(sizing)
    if not chosen:
        return order
    wanted = {str(x).strip().lower() for x in ([chosen] if isinstance(chosen, str) else chosen)}
    keep = [a for a in order if a in wanted]
    unknown = sorted(w for w in wanted if w not in avatars_mod.AVATARS)
    if unknown:
        notes.append("Not an avatar: %s (the seven are %s)." % (", ".join(unknown), ", ".join(avatars_mod.ORDER)))
    return keep or order


def _ad_set(i: int, aid: str, base_angle: str, base_name: str, place: str, site: str, cname: str, unit: float,
            targeting: dict, dest: str, ads: dict) -> dict:
    v = copybank.meta_avatar_version(base_angle, aid, place)
    control = bool(v.get("control"))
    label = "Control" if control else v["avatar_name"]
    content = avatars_mod.GENERAL if control else aid
    link = site if control else with_param(site, avatars_mod.url_param(aid))
    url_tags = ("utm_source=facebook&utm_medium=paid_social&utm_campaign=%s&utm_content=%s&utm_term={{adset.id}}"
                % (_slug(cname), content))
    ad = {"name": "Ad%02d %s | %s" % (i, label, base_name), "primary_text": v["primary"][0],
          "alternate_text": v["primary"][1:], "headline": v["headlines"][0], "alternate_headlines": v["headlines"][1:],
          "description": v["description"], "call_to_action": v["cta"], "link": link, "url_tags": url_tags,
          "creative": ("one video of the base angle with no callout" if control else
                       "one video: %s, the callout spoken and on screen in the first five seconds" % v["visual"]),
          "post_first": True, "status": "PAUSED"}
    aset = {"name": "AS%02d %s | %s" % (i, label, base_name), "avatar": content, "avatar_name": label,
            "angle": base_angle, "hook": v["hook"], "visual": v["visual"], "review": bool(v.get("review")),
            "control": control, "says": ("the base angle with no callout" if control else
                                         "%s, as the first line: %s" % (v["avatar_name"], v["hook"])),
            "note": v.get("note") or "", "status": "PAUSED", "daily_budget": round(unit, 2), "billing_event": "IMPRESSIONS",
            "bid_strategy": "LOWEST_COST_WITHOUT_CAP", "attribution_spec": ATTRIBUTION,
            "targeting": dict(targeting, excluded_custom_audiences=[
                {"name": "AS%02d video viewers, 3 seconds, 365 days" % i, "kind": "engagement",
                 "rule": "watched 3 seconds of this ad set's own video", "retention_days": 365},
                {"name": "CRM list (sellers already in the CRM)", "kind": "customer list"}]),
            "ad": ad}
    if dest == "website":
        aset.update(optimization_goal="OFFSITE_CONVERSIONS",
                    promoted_object={"pixel_id": ads.get("meta_pixel_id") or "", "custom_event_type": "LEAD"},
                    destination_type="WEBSITE")
    else:
        aset.update(optimization_goal="LEAD_GENERATION", destination_type="ON_AD",
                    promoted_object={"page_id": ads.get("meta_page_id") or ""})
    return aset


def copy_lines(spec: dict) -> list[tuple[str, str]]:
    """(channel, line) for every line of copy in a spec, live ad sets and bench alike."""
    out: list[tuple[str, str]] = []
    for aset in list(spec.get("ad_sets") or []) + list(spec.get("bench") or []):
        ad = aset.get("ad") or {}
        for t in [ad.get("primary_text", "")] + list(ad.get("alternate_text") or []):
            out.append(("meta_ad", t))
        for t in [ad.get("headline", "")] + list(ad.get("alternate_headlines") or []) + [ad.get("description", "")]:
            out.append(("meta_headline", t))
    form = spec.get("lead_form") or {}
    intro = form.get("intro") or {}
    closing = form.get("closing") or {}
    out += [("meta_headline", intro.get("headline", "")), ("meta_ad", intro.get("body", "")),
            ("meta_headline", (form.get("thank_you") or {}).get("headline", "")),
            ("meta_ad", (form.get("thank_you") or {}).get("body", "")),
            ("meta_headline", closing.get("headline", "")), ("meta_ad", closing.get("body", ""))]
    return [(c, t) for c, t in out if t]


def check(spec: dict) -> list[str]:
    """What is wrong with a spec, in plain words: the Housing category missing, targeting the category does
    not allow (age, gender, ZIP codes, a small radius, an excluded location, lookalikes), a campaign budget,
    anything not paused, an ad set holding more than one creative, an ad set without its own viewers excluded,
    an ad set past the daily cap, an avatar's link without its a= parameter, copy that breaks a rule, a form
    without the consent words, the address first or the county close, or a form question it may never ask."""
    out: list[str] = []
    c = spec.get("campaign") or {}
    if HOUSING not in (c.get("special_ad_categories") or []):
        out.append("the campaign does not declare the Housing special ad category")
    if c.get("status") != "PAUSED":
        out.append("the campaign is not paused")
    if c.get("is_adset_budget_sharing_enabled") or c.get("daily_budget") or c.get("lifetime_budget"):
        out.append("the budget sits on the campaign; put it on the ad sets")
    cap = _num((spec.get("ladder") or {}).get("cap_daily")) or AD_SET_CAP_DAILY
    for aset in list(spec.get("ad_sets") or []) + list(spec.get("bench") or []):
        n = aset.get("name") or "an ad set"
        t = aset.get("targeting") or {}
        ad = aset.get("ad") or {}
        if aset.get("status") != "PAUSED" or ad.get("status") != "PAUSED":
            out.append("%s is not paused" % n)
        if int(t.get("age_min") or 18) != 18 or int(t.get("age_max") or 65) != 65:
            out.append("%s narrows age, which Housing does not allow" % n)
        if t.get("genders"):
            out.append("%s targets a gender, which Housing does not allow" % n)
        geo = t.get("geo_locations") or {}
        if geo.get("zips"):
            out.append("%s targets ZIP codes, which Housing does not allow" % n)
        if t.get("excluded_geo_locations"):
            out.append("%s excludes a location, which Housing does not allow" % n)
        for loc in geo.get("custom_locations") or []:
            r = float(loc.get("radius") or 0)
            miles = r * 0.621371 if str(loc.get("distance_unit") or "mile").startswith("kilo") else r
            if miles < HOUSING_LIMITS["min_radius_miles"]:
                out.append("%s uses a %.0f mile radius; Housing needs at least %d" % (n, miles, HOUSING_LIMITS["min_radius_miles"]))
        if any("lookalike" in str(a).lower() for a in (t.get("custom_audiences") or [])):
            out.append("%s uses a lookalike audience, which Housing does not allow" % n)
        if isinstance(aset.get("ads"), list) and len(aset["ads"]) > 1:
            out.append("%s holds %d creatives; one creative per ad set" % (n, len(aset["ads"])))
        excl = t.get("excluded_custom_audiences") or []
        if not any("viewer" in str(e).lower() for e in excl):
            out.append("%s does not exclude the viewers of its own video" % n)
        daily = _num(aset.get("daily_budget"))
        if daily is not None and daily > cap + 0.005:
            out.append("%s runs %s a day, past the %s cap for one ad set" % (n, _money(daily), _money(cap)))
        aid = str(aset.get("avatar") or "")
        if aid in avatars_mod.AVATARS and ad.get("link") and ("a=%s" % aid) not in ad["link"]:
            out.append("%s links without a=%s, so the page cannot say what the ad said" % (n, aid))
    for channel, line in copy_lines(spec):
        extra = {"in_housing_category": HOUSING in (c.get("special_ad_categories") or [])}
        if channel == "meta_ad":
            extra["hook"] = copybank.hook(line)
        for f in compliance.blocking(compliance.check(line, channel, extra=extra)):
            out.append("copy: %s ('%s')" % (f, line[:80]))
    form = spec.get("lead_form") or {}
    if form:
        consent = (form.get("consent") or {}).get("text", "")
        if not compliance.CONSENT.search(consent):
            out.append("the lead form has no consent words beside the phone field")
        qs = form.get("questions") or []
        keys = [q.get("key") for q in qs]
        if keys[:1] != ["street_address"]:
            out.append("the lead form does not ask for the address first")
        county = next((q for q in qs if q.get("key") == "county"), None)
        if county is not None and "Somewhere else" not in (county.get("options") or []):
            out.append("the county question has no 'Somewhere else' answer to close the form on")
        for q in qs:
            label = str(q.get("label") or "")
            if q.get("type") == "CUSTOM" and FORM_NEVER.search(label):
                out.append("the lead form asks about %s, which it never asks" % FORM_NEVER.search(label).group(0))
    return out


# ---------------------------------------------------------------------- judging
def judge(stats: dict, target_cpl: float, best_cpl: float | None = None, rules: dict | None = None) -> tuple[str, str]:
    """One ad set judged by the rules: (verdict, why). stats: spend, leads (qualified, lifetime), hours_live,
    days_live, impressions, link_ctr (percent), weekly_frequency, spend_3d, leads_3d, spend_7d, leads_7d,
    daily_budget, and optionally hours_since_change. A missing daily budget counts as the first rung; missing
    7-day numbers fall back to lifetime. Verdicts: too_early, step_up, hold, step_back, pause, rotate, fix_hook,
    refresh."""
    r = dict(RULES, **(rules or {}))
    s = stats or {}
    spend = _num(s.get("spend")) or 0.0
    leads = _num(s.get("leads")) or 0.0
    target = _num(target_cpl) or 0.0
    hours = _num(s.get("hours_live"))
    days = _num(s.get("days_live"))
    if days is None:
        days = (hours or 0.0) / 24.0
    if hours is None:
        hours = days * 24.0
    first = _num(r.get("first_rung")) or MICRO_DAILY
    daily = _num(s.get("daily_budget"))
    now = daily if daily is not None else first
    on_first = now <= first + 0.005
    if hours < r["wait_hours"]:
        return "too_early", "live %d hours; never judged inside %d" % (hours, r["wait_hours"])
    if target and spend < target * r["judge_after_target_x"]:
        return "too_early", "spent %s, under one target cost per qualified lead (%s)" % (_money(spend), _money(target))
    judged = days >= r["judge_days"] or bool(target and spend >= target * r["judge_target_x"])
    s3, l3 = _num(s.get("spend_3d")), _num(s.get("leads_3d"))
    s7, l7 = _num(s.get("spend_7d")), _num(s.get("leads_7d"))
    if s7 is None and l7 is None:
        s7, l7 = spend, leads
    if target and leads == 0 and spend >= target * r["kill_after_target_x"]:
        if days >= r["judge_days"]:
            if on_first:
                return "pause", "spent %s (%g target costs) over %d days with no qualified lead, on the first rung" % (
                    _money(spend), r["kill_after_target_x"], days)
            return "step_back", "no qualified lead on %s over %d days; step back a rung before pausing" % (_money(spend), days)
        return "hold", "no qualified lead on %s yet after %d days; judged at %d days, paused then if none comes" % (
            _money(spend), days, r["judge_days"])
    if target and judged and not on_first and s3 is not None:
        if l3 and s3 / l3 >= target * r["step_back_cpl_target_x"]:
            return "step_back", "%s a qualified lead over the last 3 days, %g times the target or more" % (
                _money(s3 / l3), r["step_back_cpl_target_x"])
        if not l3 and s3 >= target * r["step_back_spend_target_x"]:
            return "step_back", "no qualified lead on %s over the last 3 days (%g target costs)" % (
                _money(s3), r["step_back_spend_target_x"])
    cpl = spend / leads if leads else None
    best = _num(best_cpl)
    if judged and cpl and best and cpl >= best * r["rotate_ratio"]:
        if on_first:
            return "rotate", "%s a qualified lead against the best ad set's %s: rotate in the next avatar on the bench" % (
                _money(cpl), _money(best))
        return "step_back", "%s a qualified lead against the best ad set's %s; step back a rung before rotating it out" % (
            _money(cpl), _money(best))
    imp = _num(s.get("impressions")) or 0.0
    ctr = _num(s.get("link_ctr"))
    if ctr is not None and imp >= r["min_impressions"] and ctr < r["min_link_ctr_pct"]:
        return "fix_hook", ("link click rate %.2f%% after %s impressions: re-cut the first line and the first five "
                            "seconds" % (ctr, "{:,.0f}".format(imp)))
    freq = _num(s.get("weekly_frequency"))
    if freq is not None and freq > r["max_weekly_frequency"]:
        return "refresh", "each person saw it %.1f times this week: a new first few seconds on the same body" % freq
    if target:
        up = ""
        if s3 is not None and l3 and l3 >= r["step_up_min_leads_3d"] and s3 / l3 <= target * r["step_up_cpl_target_x"]:
            up = "%s a qualified lead over the last 3 days on %d leads" % (_money(s3 / l3), l3)
        elif s7 is not None and l7 and l7 >= r["step_up_min_leads_7d"] and s7 / l7 <= target * r["step_up_7d_cpl_target_x"]:
            up = "%s a qualified lead over the last 7 days on %d leads" % (_money(s7 / l7), l7)
        if up:
            since = _num(s.get("hours_since_change"))
            if since is not None and since < r["min_hours_between_changes"]:
                return "hold", "%s, but it changed %d hours ago; one change per ad set per day" % (up, since)
            nxt = next_rung(now, _num(r.get("cap_daily")) or AD_SET_CAP_DAILY)
            if nxt <= now + 0.005:
                return "hold", "%s, already at the %s cap" % (up, _money(now))
            return "step_up", "%s, under the target: move it from %s to %s a day" % (up, _money(now), _money(nxt))
    return "hold", ("%s a qualified lead" % _money(cpl)) if cpl else "no qualified lead yet, inside the limits"


def judge_budget(stats: dict, target_cpl: float, best_cpl: float | None = None, rules: dict | None = None) -> dict:
    """judge, plus the money: {"verdict", "why", "daily_now", "daily_next"}, where daily_next is the rung to
    move to (0.0 for a pause or a rotation)."""
    r = dict(RULES, **(rules or {}))
    verdict, why = judge(stats, target_cpl, best_cpl, rules)
    daily = _num((stats or {}).get("daily_budget"))
    now = daily if daily is not None else (_num(r.get("first_rung")) or MICRO_DAILY)
    if verdict == "step_up":
        nxt = next_rung(now, _num(r.get("cap_daily")) or AD_SET_CAP_DAILY)
    elif verdict == "step_back":
        nxt = prev_rung(now)
    elif verdict in ("pause", "rotate"):
        nxt = 0.0
    else:
        nxt = now
    return {"verdict": verdict, "why": why, "daily_now": round(now, 2), "daily_next": round(nxt, 2)}


# ---------------------------------------------------------------------- reading it
def summary(spec: dict) -> list[str]:
    b = spec.get("budget") or {}
    c = spec.get("campaign") or {}
    n = len(spec.get("ad_sets") or [])
    lines = ["%s: Housing special ad category, %s, %d micro setup%s live at %s a day%s and %d on the bench, all "
             "paused." % (c.get("name"), "own page" if spec.get("destination") == "website" else "instant form", n,
                          "" if n == 1 else "s", _money(float(b.get("per_ad_set_daily") or 0)),
                          "" if n == 1 else " each", len(spec.get("bench") or []))]
    lines.append("Ladder: %s; one change per ad set per day. Launch order: %s." % (
        (spec.get("ladder") or {}).get("words") or ladder_words(), spec.get("ranked_from") or "the default order"))
    for aset in spec.get("ad_sets") or []:
        lines.append("%s: \"%s\" (%s)%s" % (aset["name"], aset.get("hook", ""), aset.get("visual", ""),
                                            "; a person reads it first" if aset.get("review") else ""))
    lines += list(spec.get("notes") or [])
    if spec.get("problems"):
        lines.append("%d problem(s) to fix before building, first: %s" % (len(spec["problems"]), spec["problems"][0]))
    return lines


def as_markdown(spec: dict) -> str:
    """The spec as a page a person builds from in Ads Manager."""
    c, b, form = spec.get("campaign") or {}, spec.get("budget") or {}, spec.get("lead_form") or {}
    lad = spec.get("ladder") or {}
    out = ["# %s" % c.get("name", "Meta campaign"), "",
           "Objective %s, the Housing special ad category, budgets on the ad sets, lowest cost bidding, everything "
           "paused. %s." % (c.get("objective"), b.get("note", "")), "",
           "Base angle: %s. Launch order: %s." % (spec.get("base_name", ""), spec.get("ranked_from", "")), "",
           "## Structure", "", spec.get("structure", ""), ""]
    out += ["## Micro setups (live)", ""]
    for aset in spec.get("ad_sets") or []:
        out += _aset_md(aset)
    if spec.get("bench"):
        out += ["## On the bench (rotate in when one is paused, in this order)", ""]
        out += ["- %s: \"%s\" (%s)" % (a["name"], a.get("hook", ""), a.get("visual", "")) for a in spec["bench"]]
        out.append("")
    out += ["## The ladder", "", "Each micro setup starts at %s a day. A winner climbs where it sits: %s. A loser "
            "steps back a rung before it is paused. One change per ad set per day." % (
                _money(float(lad.get("first_rung") or MICRO_DAILY)), lad.get("words") or ladder_words()), ""]
    out += ["## What to film", "", "A real person films every version; no AI presenter or clone. The face in the ad "
            "is the face on the page. Post each ad from a page post first.", ""]
    out += ["- %s: %s; say \"%s\" in the first five seconds%s." % (f["ad_set"], f["visual"], f["callout"],
                                                                   "" if f["live"] else " (bench)")
            for f in spec.get("film") or []]
    out.append("")
    out += ["## Targeting the Housing category allows", ""]
    lim = spec.get("limits") or {}
    out += ["- %s" % lim.get(k, {}).get("says", "") for k in ("age", "gender", "zip_codes", "location_exclusions",
                                                                "detailed_targeting", "lookalikes", "custom_audiences",
                                                                "advantage_audience") if isinstance(lim.get(k), dict)]
    out += ["- %s" % lim.get("locations", ""), "- Read %s; confirm in Ads Manager before launch." % lim.get("verified", ""), ""]
    out += ["## Lead form (when no page is ready)", "", "Form: %s, phone verification on." % form.get("form_type", ""), ""]
    for q in form.get("questions") or []:
        out.append("- %s%s" % (q.get("label") or q.get("type"), (": " + ", ".join(q["options"])) if q.get("options") else ""))
    closing = form.get("closing") or {}
    if closing:
        out += ["", "An answer of '%s' closes the form as a non-lead: %s" % (closing.get("answer"), closing.get("body"))]
    out += ["", "Consent beside the phone field: %s" % (form.get("consent") or {}).get("text", ""),
            "", "Never asked: %s." % ", ".join(form.get("never_ask") or []), ""]
    out += ["## Creative", ""] + ["- %s" % v for v in (spec.get("creative") or {}).values()] + [""]
    out += ["## Judging rules", ""] + ["- %s" % r for r in spec.get("rule_words") or []] + [""]
    out += ["## Before anything spends", ""] + ["- %s" % r for r in spec.get("checklist") or []] + [""]
    if spec.get("problems"):
        out += ["## Problems to fix first", ""] + ["- %s" % p for p in spec["problems"]] + [""]
    if spec.get("notes"):
        out += ["## Before you build", ""] + ["- %s" % n for n in spec["notes"]] + [""]
    return "\n".join(out)


def _aset_md(aset: dict) -> list[str]:
    ad = aset.get("ad") or {}
    out = ["### %s" % aset["name"], ""]
    if aset.get("control"):
        out.append("The control: the base angle with no callout.")
    else:
        out.append("Avatar: %s. Callout, the first line and the first five seconds: %s%s" % (
            aset.get("avatar_name", ""), aset.get("hook", ""), " (a person reads it before it runs)" if aset.get("review") else ""))
        out.append("The one visual: %s." % aset.get("visual", ""))
    out += ["Daily budget: $%.2f, the first rung. Optimization: %s." % (float(aset.get("daily_budget") or 0),
                                                                        aset.get("optimization_goal")), "",
            "Primary text: %s" % ad.get("primary_text", ""), ""]
    for alt in ad.get("alternate_text") or []:
        out += ["Alternate text: %s" % alt, ""]
    out += ["Headline: %s (alternate: %s)" % (ad.get("headline", ""), ", ".join(ad.get("alternate_headlines") or [])),
            "Description: %s. Button: %s." % (ad.get("description", ""), ad.get("call_to_action", "")),
            "Link: %s" % (ad.get("link") or "the instant form"), "URL tags: %s" % ad.get("url_tags", "")]
    if aset.get("note"):
        out.append("Note: %s." % aset["note"])
    out.append("")
    return out
