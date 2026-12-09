"""What's normal for a home buyer's seller lead ads: the ranges the team holds a number against.

Portable: standard library only, no SiftStack imports (a community skill can carry this file).

Every figure says what kind it is:

  industry  published agency and vendor data on seller lead ads, 2021 to 2026;
  derived   worked out here from the industry figures (the arithmetic is in its basis);
  assumed   a starting target the published data does not cover.

All of it is directional. The team says CAVEAT wherever it shows one, and the install's own numbers
replace them after 20 leads.

Three market sizes. "mid" is a Knoxville-size market and carries the figures as the data gives them.
"small" and "metro" change the Google costs: competitive metros pay $30 to $100 or more a click and
$250 to $500 a lead, while small markets can sit under $20 a click with thin volume. The derived Google
costs scale with the cost of a lead; Meta and the funnel rates are not split by market in the data, so
they stand for every size.

Units: "usd" dollars, "pct" a percent number (40 means 40%, never 0.4), "count", "minutes". A figure with
only a low is a minimum (a qualified rate of 40% or more); with only a high, a maximum (a junk share of 15%
or less). judge() says where a number sits in plain words; expected() turns a monthly budget into planning
ranges for clicks, leads, qualified leads, appointments and contracts.
"""
from __future__ import annotations

import math

AS_OF = "2026-12-04"
MARKETS = ("small", "mid", "metro")
CAVEAT = ("industry figures (agency and vendor data, 2021 to 2026), directional; "
          "replace with your own after 20 leads")
KIND_SAY = {
    "industry": CAVEAT,
    "derived": "worked out from the industry figures, directional; replace with your own after 20 leads",
    "assumed": "a starting target with no published figure behind it; replace with your own after 20 leads",
}
MIN_OWN_LEADS = 20                # after this many leads the install's own numbers replace these
MAX_PROFIT_SHARE = 20.0           # ad spend per closed deal stays under this percent of the deal's gross profit
METRICS = (
    "google_cpc", "google_ctr", "google_click_to_lead", "google_cpl", "meta_cpl", "meta_link_ctr",
    "google_leads_per_contract", "meta_leads_per_contract", "google_spend_per_contract", "meta_spend_per_contract",
    "qualified_rate_google", "qualified_rate_meta", "lead_to_appointment_google", "lead_to_appointment_meta",
    "cost_per_appointment_google", "cost_per_appointment_meta", "spend_per_contract", "spend_per_closed_deal",
    "junk_share_max", "speed_to_dial_minutes", "contact_48h", "stage_uploads_24h",
)

# The mid-size market. (low, high, unit, say, phrase, kind, better, basis[, plan]). say is the metric in plain
# words; phrase puts a value into a sentence ({v}); better says which way is good ("low" for a cost).
_MID = {
    "google_cpc": (15, 40, "usd", "cost per Google click", "{v} a Google click", "assumed", "low",
                   "a planning range for a market this size; the industry average was about $25 a click in 2024"),
    "google_ctr": (4, 7, "pct", "Google click rate", "a Google click rate of {v}", "industry", "high",
                   "about 5% of the people who see a seller ad click it"),
    "google_click_to_lead": (10, 20, "pct", "Google click to lead rate", "a Google click to lead rate of {v}",
                             "industry", "high", "the share of ad clicks that become a lead"),
    "google_cpl": (150, 280, "usd", "cost per Google lead", "{v} a Google lead", "assumed", "low",
                   "a planning range for a market this size; the industry runs about $250 or less a lead"),
    "meta_cpl": (40, 100, "usd", "cost per Meta lead", "{v} a Meta lead", "industry", "low",
                 "seller lead ads on Facebook and Instagram; the data has no split by market size"),
    "meta_link_ctr": (0.7, None, "pct", "Meta link click rate", "a Meta link click rate of {v}", "assumed", "high",
                      "under this after 2,000 impressions, the first seconds of the ad are not stopping sellers"),
    "google_leads_per_contract": (10, 15, "count", "Google leads per contract", "{v} Google leads a contract",
                                  "industry", "low", "how many Google leads one contract takes"),
    "meta_leads_per_contract": (20, 30, "count", "Meta leads per contract", "{v} Meta leads a contract",
                                "industry", "low", "Meta leads are earlier in the decision, so it takes more of them"),
    "google_spend_per_contract": (2100, 3100, "usd", "Google spend per contract", "{v} of Google spend a contract",
                                  "derived", "low", "about $208 a lead ($25 a click at a 12% click to lead rate) "
                                  "times 10 to 15 leads a contract"),
    "meta_spend_per_contract": (1000, 5000, "usd", "Meta spend per contract", "{v} of Meta spend a contract",
                                "derived", "low", "$40 to $100 a lead times 25 to 50 leads a closed deal; plan on $2,500",
                                2500),
    "qualified_rate_google": (40, None, "pct", "Google qualified rate", "a Google qualified rate of {v}", "assumed",
                              "high", "the share of leads the lead manager marks qualified"),
    "qualified_rate_meta": (20, None, "pct", "Meta qualified rate", "a Meta qualified rate of {v}", "assumed", "high",
                            "the share of leads the lead manager marks qualified"),
    "lead_to_appointment_google": (25, 35, "pct", "Google lead to appointment rate",
                                   "a Google lead to appointment rate of {v}", "assumed", "high",
                                   "the share of leads that book a walkthrough"),
    "lead_to_appointment_meta": (10, 20, "pct", "Meta lead to appointment rate", "a Meta lead to appointment rate of {v}",
                                 "assumed", "high", "the share of leads that book a walkthrough"),
    "cost_per_appointment_google": (500, 930, "usd", "cost per Google appointment", "{v} a Google appointment",
                                    "derived", "low", "the cost of a lead over the middle of the lead to appointment "
                                    "rate (30%); plan on about $800", 800),
    "cost_per_appointment_meta": (270, 670, "usd", "cost per Meta appointment", "{v} a Meta appointment", "derived", "low",
                                  "the cost of a lead over the middle of the lead to appointment rate (15%); plan on "
                                  "about $500", 500),
    "spend_per_contract": (None, 3500, "usd", "ad spend per contract", "{v} of ad spend a contract", "derived", "low",
                           "Google and Meta together, about three dollars of Google for every one of Meta"),
    "spend_per_closed_deal": (None, 4500, "usd", "ad spend per closed deal", "{v} of ad spend a closed deal", "derived",
                              "low", "ad spend per contract over a contract to close rate near 78%, and under 20% of "
                              "the deal's gross profit"),
    "junk_share_max": (None, 15, "pct", "junk share", "a junk share of {v}", "assumed", "low",
                       "duplicates, out of the area, bad numbers, not the owner, listed with an agent, tests and bots"),
    "speed_to_dial_minutes": (None, 5, "minutes", "median minutes to the first dial", "a median of {v} to the first dial",
                              "assumed", "low", "from when a lead can be called to the first dial, the middle lead"),
    "contact_48h": (60, None, "pct", "leads reached within 48 hours", "{v} of leads reached within 48 hours", "assumed",
                    "high", "a real conversation, not a voicemail"),
    "stage_uploads_24h": (95, None, "pct", "stage changes sent up within 24 hours",
                          "{v} of stage changes sent up within 24 hours", "industry", "high",
                          "both ad platforms ask for a daily upload of lead stages, and Meta drops an event older "
                          "than 7 days"),
}

# What changes for a small market and a competitive metro: (low, high, kind, basis) per Google cost.
_MARKET = {
    "small": {"google_cpc": (10, 20, "assumed", "small markets can sit under $20 a click, with thin volume"),
              "google_cpl": (90, 180, "assumed", "about six tenths of a mid-size market's, in step with the cost "
                                                "of a click")},
    "metro": {"google_cpc": (30, 100, "industry", "competitive metros pay $30 to $100 or more a click"),
              "google_cpl": (250, 500, "assumed", "a competitive metro's seller leads")},
}
_GOOGLE_SCALED = ("google_spend_per_contract", "cost_per_appointment_google")    # scale with the cost of a lead
_BLENDED = ("spend_per_contract", "spend_per_closed_deal")      # three parts Google to one part Meta
GOOGLE_SHARE = 0.75

# The planning numbers expected() uses: the middle half of the normal Google click cost and click to lead
# rate (the extremes would compound into a range too wide to plan on), Meta at the cheaper part of its
# normal range where the seller lead data clusters, and each channel carried down the funnel at one rate
# (contracts at the slow end of leads per contract, so the range never promises more than the data does).
PLAN = {"google_cpc_band": (0.25, 0.75), "google_click_to_lead_band": (0.25, 0.75), "meta_cpl": (40.0, 75.0),
        "qualified": {"google_search": 0.40, "meta": 0.20}, "appointment": {"google_search": 0.30, "meta": 0.15},
        "leads_per_contract": {"google_search": 15.0, "meta": 30.0}}


def _round_money(v: float) -> float:
    """Half up to $10 under $1,000 and to $100 above, so a derived figure never claims more precision."""
    step = 10.0 if abs(v) < 1000 else 100.0
    return math.floor(v / step + 0.5) * step


def _entry(market: str, metric: str, row: tuple) -> dict:
    low, high, unit, say, phrase, kind, better, basis = row[:8]
    out = {"low": low, "high": high, "unit": unit, "say": say, "kind": kind, "phrase": phrase, "better": better,
           "basis": basis, "market": market}
    if len(row) > 8:
        out["plan"] = row[8]
    return out


def _mid_point(row: tuple) -> float:
    return (float(row[0]) + float(row[1])) / 2.0


def _build() -> dict:
    out = {}
    mid_cpl = _mid_point(_MID["google_cpl"])
    for market in MARKETS:
        table = {m: _entry(market, m, row) for m, row in _MID.items()}
        for m, (low, high, kind, basis) in (_MARKET.get(market) or {}).items():
            table[m].update(low=low, high=high, kind=kind, basis=basis)
        if market != "mid":
            factor = _mid_point((table["google_cpl"]["low"], table["google_cpl"]["high"])) / mid_cpl
            blend = GOOGLE_SHARE * factor + (1 - GOOGLE_SHARE)
            for m in _GOOGLE_SCALED + _BLENDED:
                f = factor if m in _GOOGLE_SCALED else blend
                e = table[m]
                e.update(low=_round_money(e["low"] * f) if e["low"] is not None else None,
                         high=_round_money(e["high"] * f) if e["high"] is not None else None, kind="derived",
                         basis="the mid-size figure scaled by this market's cost per Google lead (%s); %s" % (
                             "{:.2f}".format(f), e["basis"]))
                if "plan" in e:
                    e["plan"] = _round_money(e["plan"] * f)
        out[market] = table
    return out


RANGES: dict[str, dict[str, dict]] = _build()


def _market(market) -> str:
    v = str(market or "").strip().lower().replace("-", "").replace(" ", "")
    aliases = {"small": "small", "smallmarket": "small", "rural": "small", "town": "small",
               "mid": "mid", "midsize": "mid", "medium": "mid", "middle": "mid",
               "metro": "metro", "large": "metro", "big": "metro", "major": "metro", "bigcity": "metro"}
    return aliases.get(v, "mid")


MARKET_WORDS = {"small": "a small market (a town or a small metro)",
                "mid": "a mid-size market (about the size of Knoxville)",
                "metro": "a competitive metro (a large city where many buyers bid on the same searches)"}


def market_words(market: str = "mid") -> str:
    """A market size in words, for a line that names whose normal it is."""
    return MARKET_WORDS[_market(market)]


def market_for(profile: dict | None) -> str:
    """The profile's ads.market_size (small, mid or metro, a few plain words accepted), else mid."""
    return _market(((profile or {}).get("ads") or {}).get("market_size") or "mid")


def get(metric: str, market: str = "mid") -> dict | None:
    """A copy of one metric's range for a market (an unknown market reads as mid); None for an unknown metric."""
    row = RANGES[_market(market)].get(str(metric or ""))
    return dict(row) if row else None


def by_market(metric: str) -> bool:
    """Whether the normal range differs by market size (then a sentence says "for a market this size")."""
    rows = [RANGES[m].get(metric) for m in MARKETS]
    return any(r and (r["low"], r["high"]) != (rows[1]["low"], rows[1]["high"]) for r in rows) if rows[1] else False


def _num(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else x


def _half_up(v: float, digits: int = 0) -> float:
    q = 10.0 ** digits
    return math.copysign(math.floor(abs(v) * q + 0.5 + 1e-9) / q, v)


def fmt(value: float, unit: str) -> str:
    """A value in its unit: $312 or $24.50, 3.1% or 33% (a whole percent from 10% up, so a rate never reads
    more precise than its sample), 12, 12 minutes or 2.5 hours."""
    v = float(value)
    if unit == "usd":
        if abs(v) < 100 and round(v, 2) != round(v):
            return "$" + "{:,.2f}".format(v)
        return "$" + "{:,.0f}".format(v)
    if unit == "pct":
        if abs(v) >= 10:
            return "{:,.0f}%".format(_half_up(v))
        return "{:g}%".format(_half_up(v, 1))
    if unit == "minutes":
        if v < 90:
            return "%s minute%s" % ("{:g}".format(round(v, 1)), "" if round(v, 1) == 1 else "s")
        return "{:g} hours".format(round(v / 60.0, 1))
    return "{:g}".format(round(v, 1))


def range_text(metric: str, market: str = "mid") -> str:
    """The normal range in words: "$150 to $280", "40% or more", "15% or less"; "" for an unknown metric."""
    r = get(metric, market)
    if not r:
        return ""
    low, high, unit = r["low"], r["high"], r["unit"]
    if low is not None and high is not None:
        if unit == "minutes":
            return "%s to %s" % ("{:g}".format(low), fmt(high, unit))
        return "%s to %s" % (fmt(low, unit), fmt(high, unit))
    if low is not None:
        return "%s or more" % fmt(low, unit)
    return "%s or less" % fmt(high, unit)


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def judge(metric: str, value: float, market: str = "mid") -> tuple[str, str]:
    """("low" | "normal" | "high" | "unknown", the plain words). The ends of a range count as normal. A
    minimum-only figure is never "high" and a maximum-only figure is never "low": past its one bound it is
    out of range, inside it is normal, so a 55% qualified rate is normal against "40% or more"."""
    r = get(metric, market)
    if not r:
        return "unknown", "no normal range is kept for %s" % (metric or "that figure")
    v = _num(value)
    if v is None:
        return "unknown", "no %s to judge yet" % r["say"]
    said = r["phrase"].format(v=fmt(v, r["unit"]))
    where = " for a market this size" if by_market(metric) else ""
    normal = range_text(metric, market)
    low, high = r["low"], r["high"]
    if low is not None and v < low:
        return "low", _sentence("%s is below the normal %s%s" % (said, normal, where))
    if high is not None and v > high:
        return "high", _sentence("%s is above the normal %s%s" % (said, normal, where))
    verb = "meets" if high is None else "is within" if low is None else "is inside"
    return "normal", _sentence("%s %s the normal %s%s" % (said, verb, normal, where))


def good(metric: str, verdict: str) -> bool | None:
    """Whether a verdict is the good side for this metric (under normal on a cost, over on a rate); None
    for normal or unknown."""
    r = get(metric)
    if not r or verdict not in ("low", "high"):
        return None
    return verdict == r["better"]


def caveat(kind: str = "industry") -> str:
    return KIND_SAY.get(kind, CAVEAT)


def profit_share(spend_per_deal: float, gross_profit: float) -> tuple[str, str]:
    """Ad spend per closed deal against MAX_PROFIT_SHARE percent of the deal's gross profit."""
    s, g = _num(spend_per_deal), _num(gross_profit)
    if s is None or not g or g <= 0:
        return "unknown", "no gross profit to hold the spend against"
    share = 100.0 * s / g
    words = "%s of ad spend a closed deal is %s of a %s gross profit" % (fmt(s, "usd"), fmt(share, "pct"), fmt(g, "usd"))
    if share > MAX_PROFIT_SHARE:
        return "high", "%s, above the normal %s or less" % (words, fmt(MAX_PROFIT_SHARE, "pct"))
    return "normal", "%s, within the normal %s or less" % (words, fmt(MAX_PROFIT_SHARE, "pct"))


def _band(market: str, metric: str, band: tuple) -> tuple[float, float]:
    r = RANGES[market][metric]
    span = float(r["high"]) - float(r["low"])
    return float(r["low"]) + band[0] * span, float(r["low"]) + band[1] * span


def _rnd(pair) -> tuple:
    return tuple(round(x, 1) for x in pair)


def _dollars(monthly: dict | None, keys: tuple) -> float:
    """The first of `keys` the month holds, as dollars (0 when absent, negative or not a number)."""
    for k in keys:
        v = _num((monthly or {}).get(k))
        if v is not None:
            return max(0.0, v)
    return 0.0


def expected(monthly: dict, market: str = "mid") -> dict:
    """Planning ranges for a month: {"google_search": {...}, "meta": {...}, "total": {...}}, each with
    "clicks", "leads", "qualified", "appointments" and "contracts" as (low, high). Google clicks are the
    spend over the planning click cost, its leads the clicks times the planning click to lead rate; Meta
    leads are the spend over the planning Meta cost per lead (Meta clicks are not estimated: None). Then
    qualified leads, appointments and contracts at one rate per channel (PLAN). Other buckets (local SEO,
    content) buy no clicks here and are left out. These are planning ranges for a market this size, never a
    promise; the install's own numbers replace them after 20 leads."""
    m = _market(market)
    g_usd = _dollars(monthly, ("google_search", "google", "google_ads"))
    m_usd = _dollars(monthly, ("meta",))
    cpc_lo, cpc_hi = _band(m, "google_cpc", PLAN["google_cpc_band"])
    ctl_lo, ctl_hi = _band(m, "google_click_to_lead", PLAN["google_click_to_lead_band"])
    clicks = (g_usd / cpc_hi, g_usd / cpc_lo) if g_usd > 0 else (0.0, 0.0)
    g_leads = (clicks[0] * ctl_lo / 100.0, clicks[1] * ctl_hi / 100.0)
    mcpl_lo, mcpl_hi = PLAN["meta_cpl"]
    m_leads = (m_usd / mcpl_hi, m_usd / mcpl_lo) if m_usd > 0 else (0.0, 0.0)

    def down(channel: str, leads: tuple, clk) -> dict:
        return {"clicks": clk, "leads": leads,
                "qualified": tuple(x * PLAN["qualified"][channel] for x in leads),
                "appointments": tuple(x * PLAN["appointment"][channel] for x in leads),
                "contracts": tuple(x / PLAN["leads_per_contract"][channel] for x in leads)}

    g = down("google_search", g_leads, clicks)
    me = down("meta", m_leads, None)
    total = {"clicks": g["clicks"]}
    for k in ("leads", "qualified", "appointments", "contracts"):
        total[k] = (g[k][0] + me[k][0], g[k][1] + me[k][1])
    # Rounded once, at the end, so a total is never the sum of two rounded halves.
    return {name: {k: (_rnd(v) if v is not None else None) for k, v in part.items()}
            for name, part in (("google_search", g), ("meta", me), ("total", total))}


def problems() -> list[str]:
    """Every range checked: each market holds every metric, low under high, a known unit and kind, and no
    dash or ellipsis character in the words. [] means clean."""
    bad = (chr(0x2014), chr(0x2013), chr(0x2026))
    out = []
    for market in MARKETS:
        table = RANGES.get(market) or {}
        for metric in METRICS:
            r = table.get(metric)
            if not r:
                out.append("%s: %s is missing" % (market, metric))
                continue
            if r["low"] is None and r["high"] is None:
                out.append("%s: %s has no bound" % (market, metric))
            if r["low"] is not None and r["high"] is not None and not float(r["low"]) < float(r["high"]):
                out.append("%s: %s low is not under high" % (market, metric))
            if r["unit"] not in ("usd", "pct", "count", "minutes"):
                out.append("%s: %s has an unknown unit" % (market, metric))
            if r["kind"] not in KIND_SAY:
                out.append("%s: %s has an unknown kind" % (market, metric))
            if r["better"] not in ("low", "high"):
                out.append("%s: %s does not say which way is good" % (market, metric))
            if "{v}" not in r["phrase"]:
                out.append("%s: %s phrase has no place for the value" % (market, metric))
            for k in ("say", "phrase", "basis"):
                if any(ch in str(r[k]) for ch in bad):
                    out.append("%s: %s %s holds a dash or an ellipsis" % (market, metric, k))
    return out
