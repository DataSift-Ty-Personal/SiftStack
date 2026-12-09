"""competitor_ads: the ads competing home buyers run in the area, how long each has run, the angles that last,
and what to learn from them (Penn's workflow, team/roster.yaml).

Sources:
  * Google's Ads Transparency Center through SerpApi (inbound/serp.py, engine google_ads_transparency_center):
    every ad an advertiser runs, its format and how many days it has shown. One search an advertiser.
  * Meta's Ad Library through Apify (the facebook-ads-scraper actor), only when APIFY_TOKEN is set: the ad's
    text, when it started, how many versions it has. The actor takes a Library link (the country sits in the
    link) and a result limit, nothing else.
Ask for one competitor by name or website, or for "map": the companies in the map pack for "we buy houses"
in the first city served (one Maps search), then each of them.

What it reads into: how long an ad has run is the honest signal (Meta hides spend for these ads), so the
longest-running ads are the ones that work. Each Meta ad's text is tagged by angle (as-is, speed, cash, the
comparison with listing, local trust) and checked for calling out the reader's situation, which Meta pulls
within days and which our own copy never does. A lesson is learned, never a line: a competitor's words and
name stay out of our ads (a trademark in ad text is refused anyway).

Money: SerpApi searches go through the inbound team's day caps (inbound/spendcap.py), at most
COMPETITOR_ADS_MAX_SEARCHES a run; Apify is estimated before it runs and booked after. On a box that may not
spend (config.task_live is false: a dry box, or a free one where no live stage queued this), it reads only
answers already in the search cache and says what it would search, unless INBOUND_SPEND_WHEN_DRY=1 lets the
inbound team spend inside its own caps.
"""
from __future__ import annotations

import csv
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus, urlparse

import requests

from .. import config, slack, store

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import compliance, history, nap, spendcap  # noqa: E402
from inbound import profile as profile_mod  # noqa: E402
from inbound import serp as serp_mod  # noqa: E402

NAME = "competitor_ads"
PROFILE = None
SERP = None             # a serp.SerpApi or a fake; None builds one with the inbound team's caps
APIFY = None            # callable(run_input) -> list of ad items; None calls Apify's API when APIFY_TOKEN is set
NOW = None
ACTOR = "apify~facebook-ads-scraper"
ANGLES = {
    "as-is": re.compile(r"\b(as[- ]is|no repairs?|any condition|don'?t fix|without (making )?repairs|fixer)\b", re.I),
    "speed": re.compile(r"\b(fast|quick(ly)?|in \d+ days|close (in|on|when)|this week|on your timeline|your schedule)\b", re.I),
    "cash": re.compile(r"\bcash\b", re.I),
    "no agent": re.compile(r"\b(agents?|realtors?|commissions?|listing|showings?|open houses?)\b", re.I),
    "local trust": re.compile(r"\b(local|family[- ]owned|neighbou?rs?|since (19|20)\d\d|years|right here in)\b", re.I),
    "simple process": re.compile(r"\b(simple|easy|steps?|how it works|no hassle|stress)\b", re.I),
}


def _setting(name: str, default: int) -> int:
    try:
        return int(float(os.environ.get(name) or default))
    except ValueError:
        return default


def _usd(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return default


def _profile() -> dict:
    return PROFILE if PROFILE is not None else profile_mod.load()


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _now() -> datetime:
    return NOW or datetime.now(timezone.utc)


def may_spend(task: dict) -> bool:
    return config.task_live(task) or (os.environ.get("INBOUND_SPEND_WHEN_DRY") or "").strip().lower() in ("1", "true", "yes", "on")


def _serp(task: dict, allow: bool):
    if SERP is not None:
        return SERP
    cap = _setting("COMPETITOR_ADS_MAX_SEARCHES", 8)
    if allow:
        on_search = spendcap.searcher(NAME, cap)
    else:
        def on_search(engine: str, usd: float) -> None:
            raise serp_mod.SearchBudget("this box does not spend on searches (dry); only cached answers were read")
    return serp_mod.SerpApi(cache_dir=history.files_dir("serp_cache"), cache_hours=72, on_search=on_search)


GENERIC = {"we", "buy", "buys", "buyer", "buyers", "home", "homes", "house", "houses", "property", "properties", "cash",
           "offer", "offers", "sell", "fast", "llc", "inc", "co", "company", "group", "the", "of", "and", "real", "estate",
           "investment", "investments", "investors", "solutions", "team", "www", "com", "net"}


def _distinct(name: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (name or "").lower()) if t not in GENERIC and len(t) > 1}


def same_company(a: str, b: str) -> bool:
    """Do two names (an advertiser and the competitor asked about, or a domain's stem) mean one company? Every
    cash buyer is called some mix of home, house, buyers and cash, so those words prove nothing: the names must
    share a word of their own, or, when one has none, read nearly the same."""
    da, db = _distinct(a), _distinct(b)
    if da and db:
        return bool(da & db)
    return nap.name_similarity(a, b) >= 0.85


def domain_or_name(text: str) -> tuple[str, str]:
    """(what to search the Transparency Center with, the name to match). A link searches by its domain."""
    t = (text or "").strip()
    if "." in t and " " not in t:
        d = nap.domain(t if t.startswith("http") else "https://" + t)
        return d, d.split(".")[0]
    return t, t


def map_pack(serp, p: dict) -> tuple[list[dict], str]:
    """The companies in the map pack for 'we buy houses <first city>', the business itself left out."""
    b, area = p.get("business") or {}, p.get("service_area") or {}
    center = area.get("center") or {}
    lat, lng = center.get("lat") or b.get("lat"), center.get("lng") or b.get("lng")
    city = (area.get("cities") or [""])[0]
    if not (lat and lng and city):
        return [], "the profile has no map spot or city, so the map pack cannot be read"
    try:
        answer = serp.maps("we buy houses %s" % city, float(lat), float(lng))
    except serp_mod.SearchBudget as exc:
        return [], str(exc)
    except serp_mod.SearchError as exc:
        return [], "the map pack could not be read (%s)" % str(exc)[:120]
    ours, site = b.get("name") or "", nap.domain(b.get("site") or "")
    out = []
    for r in serp_mod.local_results(answer)[:_setting("COMPETITOR_ADS_MAP_SIZE", 5) + 2]:
        name, web = r.get("title") or "", r.get("website") or ""
        if (ours and nap.name_similarity(name, ours) >= 0.85) or (site and web and nap.domain(web) == site):
            continue
        out.append({"name": name, "website": web})
    return out[:_setting("COMPETITOR_ADS_MAP_SIZE", 5)], ""


def google_ads_of(serp, query: str, name: str) -> tuple[list[dict], str]:
    try:
        answer = serp.ads_transparency(text=query)
    except serp_mod.SearchBudget as exc:
        return [], str(exc)
    except serp_mod.SearchError as exc:
        return [], "the Transparency Center could not be read for %s (%s)" % (name, str(exc)[:120])
    out = []
    for c in answer.get("ad_creatives") or []:
        adv = c.get("advertiser") or ""
        if name and adv and not same_company(adv, name):
            continue                      # a text search also returns other advertisers with a similar name
        out.append({"platform": "google", "advertiser": adv, "format": c.get("format", ""),
                    "days": int(c.get("total_days_shown") or 0), "first_shown": c.get("first_shown"),
                    "last_shown": c.get("last_shown"), "text": " ".join(str(c.get(k) or "") for k in ("title", "headline", "snippet")).strip(),
                    "link": c.get("details_link", ""), "variants": 1})
    return out, ""


def library_url(query: str) -> str:
    return ("https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=US"
            "&search_type=keyword_unordered&q=%s" % quote_plus(query))


def _apify(run_input: dict) -> list[dict]:
    token = (os.environ.get("APIFY_TOKEN") or "").strip()
    r = requests.post("https://api.apify.com/v2/acts/%s/run-sync-get-dataset-items" % ACTOR,
                      params={"timeout": 150}, headers={"Authorization": "Bearer %s" % token},
                      json=run_input, timeout=180)
    if r.status_code >= 400:
        raise RuntimeError("Apify answered HTTP %s" % r.status_code)
    data = r.json()
    return data if isinstance(data, list) else []


def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        for k in ("text", "markup", "body", "value"):
            if isinstance(v.get(k), str):
                return v[k]
        return ""
    if isinstance(v, list):
        return " ".join(_text(x) for x in v)
    return str(v)


def _start(v) -> datetime | None:
    if not v:
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(int(v), tz=timezone.utc)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def meta_ads_of(query: str, name: str, limit: int) -> tuple[list[dict], str, float]:
    """(ads, note, dollars) from the Meta Ad Library through Apify, or nothing with a note."""
    if APIFY is None and not (os.environ.get("APIFY_TOKEN") or "").strip():
        return [], "", 0.0
    est = limit * _usd("INBOUND_APIFY_USD_PER_AD", 0.006)
    if not spendcap.may_spend(est):
        return [], "the inbound team's money for today is spent, so the Meta Ad Library was not read", 0.0
    try:
        items = (APIFY or _apify)({"startUrls": [{"url": library_url(query)}], "resultsLimit": int(limit), "activeStatus": "active"})
    except Exception as exc:  # noqa: BLE001  (Apify down, a token refused: said, never raised)
        return [], "the Meta Ad Library could not be read (%s)" % str(exc)[:120], 0.0
    ads = []
    for raw in items:
        for ad in (raw.get("results") if isinstance(raw.get("results"), list) else [raw]):
            if not isinstance(ad, dict):
                continue
            snap = ad.get("snapshot") or {}
            page = ad.get("pageName") or ""
            if name and page and not same_company(page, name):
                continue                  # a keyword search matches ad copy, so other pages come back too
            start = _start(ad.get("startDate"))
            ads.append({"platform": "meta", "advertiser": page, "format": str(snap.get("displayFormat") or "").lower(),
                        "days": (_now() - start).days if start else 0, "first_shown": start.isoformat() if start else "",
                        "text": _text(snap.get("body")), "headline": _text(snap.get("title")),
                        "cta": _text(snap.get("ctaText")), "link": _text(snap.get("linkUrl")),
                        "variants": int(ad.get("collationCount") or 1)})
    usd = round(len(items) * _usd("INBOUND_APIFY_USD_PER_AD", 0.006), 4)
    return ads, "", usd


def angles_of(text: str) -> list[str]:
    return [k for k, rx in ANGLES.items() if rx.search(text or "")]


def calls_out_person(text: str) -> bool:
    t = text or ""
    return bool(compliance.META_ATTRIBUTE.search(t) or compliance.META_IMPLIED.search(t) or compliance.YOU_CANT_AFFORD.search(t))


def lessons(ads: list[dict]) -> list[str]:
    """What the ads say about what lasts, in plain lines."""
    out = []
    long_ = [a for a in ads if a["days"] >= 30]
    if ads:
        top = max(ads, key=lambda a: a["days"])
        out.append("Longest running: %s, a %s ad on %s for %d days." % (top["advertiser"] or "an advertiser",
                                                                       top["format"] or "", top["platform"].title(), top["days"]))
    tagged: dict[str, int] = {}
    for a in long_:
        for t in angles_of("%s %s" % (a.get("text", ""), a.get("headline", ""))):
            tagged[t] = tagged.get(t, 0) + 1
    if tagged:
        out.append("Angles in the ads running 30 days or more: %s." % ", ".join(
            "%s %d" % kv for kv in sorted(tagged.items(), key=lambda kv: -kv[1])))
    metas = [a for a in ads if a["platform"] == "meta" and a.get("text")]
    person = [a for a in metas if calls_out_person(a["text"])]
    if metas:
        out.append("%d of %d Meta ads call out the reader's situation; ads like that tend to be pulled within days, and "
                   "ours never do it." % (len(person), len(metas)))
        own = sum(1 for a in metas if a.get("link") and "facebook.com" not in a["link"])
        out.append("%d of %d Meta ads send people to the company's own page; in the competitor scan those outlived "
                   "on-platform forms." % (own, len(metas)))
    if ads:
        out.append("Learn the angle, never the line: no competitor's words or name go into our ads.")
    return out


def run(task: dict) -> dict:
    inputs = store.payload_of(task).get("inputs") or {}
    folder = _folder(task)
    base = {"run_dir": str(folder)}
    ask = str(inputs.get("competitor") or store.payload_of(task).get("details") or "").strip()
    if not ask:
        return dict(base, ok=False, problem="name a competitor (a name or a website), or say map for the companies in the map pack")
    p = _profile()
    allow = may_spend(task)
    serp = _serp(task, allow)
    if SERP is None and not serp.ready():
        return dict(base, ok=False, problem="SerpApi is not set up (SERPAPI_KEY), so the Transparency Center cannot be read")
    notes = []
    if ask.lower() in ("map", "map pack", "the map", "map pack competitors"):
        comps, note = map_pack(serp, p)
        if note:
            notes.append(note)
        targets = [(c["website"] or c["name"], c["name"]) for c in comps]
    else:
        targets = [domain_or_name(ask)]
    if not targets:
        return dict(base, ok=False, problem=notes[0] if notes else "no competitor to look up", dry=not allow)
    ads, apify_usd = [], 0.0
    meta_max = _setting("COMPETITOR_ADS_META_MAX", 3)
    for i, (query, name) in enumerate(targets):
        q = domain_or_name(query)[0] if "." in query else query
        g, note = google_ads_of(serp, q, name)
        ads += g
        if note:
            notes.append(note)
        if allow and i < meta_max:
            m, note, usd = meta_ads_of(name, name, _setting("COMPETITOR_ADS_META_ADS", 30))
            ads += m
            apify_usd += usd
            if note:
                notes.append(note)
    paid = round(getattr(serp, "paid", 0) * float(getattr(serp, "usd", 0.01)), 4)
    if apify_usd:
        spendcap.book(apify_usd)
    if paid or apify_usd:
        store.add_spend(int(task["id"]), paid + apify_usd, "inbound competitor ads (searches and the Ad Library)")
    ads.sort(key=lambda a: -a["days"])
    by_adv: dict[str, dict] = {}
    for a in ads:
        row = by_adv.setdefault(a["advertiser"] or "unknown", {"advertiser": a["advertiser"] or "unknown", "google": 0, "meta": 0,
                                                               "longest_days": 0})
        row[a["platform"]] += 1
        row["longest_days"] = max(row["longest_days"], a["days"])
    files = folder / "files"
    with (files / "competitor_ads.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["platform", "advertiser", "format", "days", "first_shown", "variants", "angles",
                                          "calls_out_person", "headline", "text", "cta", "link"],
                           extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for a in ads:
            w.writerow(dict(a, angles=", ".join(angles_of("%s %s" % (a.get("text", ""), a.get("headline", "")))),
                            calls_out_person="yes" if calls_out_person(a.get("text", "")) else ""))
    learn = lessons(ads)
    md = ["# Competitor ads: %s" % ask, ""] + ["- %s: %d Google, %d Meta, longest %d days" % (
        r["advertiser"], r["google"], r["meta"], r["longest_days"]) for r in by_adv.values()]
    md += ["", "## What to learn", ""] + ["- %s" % x for x in learn]
    if notes:
        md += ["", "## Notes", ""] + ["- %s" % n for n in dict.fromkeys(notes)]
    (files / "competitor_ads.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return dict(base, ok=True, ask=ask, dry=not allow, advertisers=list(by_adv.values())[:10], ads=len(ads),
                google=sum(1 for a in ads if a["platform"] == "google"), meta=sum(1 for a in ads if a["platform"] == "meta"),
                lessons=learn, notes=list(dict.fromkeys(notes)), searched=len(targets),
                usd=round(paid + apify_usd, 4), files=["competitor_ads.md", "competitor_ads.csv"],
                ad_library=bool(APIFY is not None or (os.environ.get("APIFY_TOKEN") or "").strip()))


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        return "No competitor ads yet: %s." % (result.get("problem") or "no reason given")
    lines = ["Competitor ads for %s: %d ads (%d Google, %d Meta) from %d advertiser(s)%s." % (
        result["ask"], result["ads"], result["google"], result["meta"], len(result.get("advertisers") or []),
        (", about $%.2f of searches" % result["usd"]) if result.get("usd") else "")]
    for r in (result.get("advertisers") or [])[:5]:
        lines.append("  %s: %d Google, %d Meta, longest %d days" % (r["advertiser"], r["google"], r["meta"], r["longest_days"]))
    lines += ["  %s" % x for x in (result.get("lessons") or [])[:4]]
    if result.get("dry"):
        lines.append("This box does not spend on searches yet (dry), so only answers already in the cache were read; "
                     "INBOUND_SPEND_WHEN_DRY=1 lets the inbound team search inside its own day caps.")
    if not result.get("ad_library"):
        lines.append("The Meta Ad Library needs APIFY_TOKEN; without it this is Google only.")
    for n in (result.get("notes") or [])[:2]:
        lines.append(n[:1].upper() + n[1:] + ("" if n.endswith(".") else "."))
    link = slack.file_url(task["id"], "competitor_ads.md")
    lines.append("File: competitor_ads.md%s" % ((": " + link) if link else ""))
    return "\n".join(lines)
