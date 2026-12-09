"""Citation audit: is the business listed on the directories that matter, and does each listing carry the
same name, phone and website as the business's own site?

Portable: standard library plus requests (through serp.SerpApi), no SiftStack imports.

Method, one search per directory plus two web-wide searches:
  site:<directory> "<business name>"   finds the listing (or proves there is none)
  "<phone>" -<own domain>              finds every page that prints the phone, including listings under
                                        an old or misspelled name, the duplicates that split prominence
Each result's title and snippet are read for a name and a phone and compared with nap.consistency().
A listing the search cannot see is reported as "not found", never as "missing" for certain: some
directories hide listings from Google, so a person checks those by hand.
"""
from __future__ import annotations

import re

from . import nap
from .serp import SearchBudget, SearchError

# The directories that matter for a home buying company, most important first. Data aggregators feed
# hundreds of smaller sites, so a wrong record there spreads; they are listed for a person to check.
DIRECTORIES = [
    ("Google Business Profile", "google.com/maps", "the map pack itself (checked by the rank grid and review watch)"),
    ("Bing Places", "bing.com/maps", "Bing, Copilot and ChatGPT search read it"),
    ("Apple Business", "maps.apple.com", "Apple Maps and Siri (formerly Apple Business Connect)"),
    ("Facebook", "facebook.com", "a page with the same name and phone"),
    ("Yelp", "yelp.com", "feeds Apple Maps and many assistants"),
    ("Better Business Bureau", "bbb.org", "the trust check sellers run"),
    ("Nextdoor", "nextdoor.com", "neighbors recommend local businesses there"),
    ("Yellow Pages", "yellowpages.com", "an old but still-read listing"),
    ("Manta", "manta.com", "small business directory"),
    ("Foursquare", "foursquare.com", "a data source for many apps"),
    ("MapQuest", "mapquest.com", "fed by aggregators"),
    ("Chamber of Commerce", "chamberofcommerce.com", "national chamber directory"),
    ("Alignable", "alignable.com", "local business network"),
    ("LinkedIn", "linkedin.com/company", "the company page"),
    ("YouTube", "youtube.com", "a channel with the business name"),
]
AGGREGATORS = ["Data Axle (Infogroup)", "TransUnion Digital Business Profile (formerly Neustar Localeze)", "Foursquare"]
PHONE_RX = re.compile(r"\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")
# A name this close is the business whatever the listing shows. Below it a listing counts as ours only when it shows
# our phone, our site or one of our towns (live 2026-12-08: a business with a shorter version of our name on a
# Memphis Yelp page read as our Knoxville business, listed and consistent, and a review channel with that shorter
# name as our YouTube listing with the wrong name).
SURE_NAME = 0.9
# Pages that print every phone number they can scrape say nothing about the business (live 2026-12-08: all 10 "our
# phone under another name" results for a real business were phone-lookup pages on storage buckets and throwaway
# domains).
JUNK_HOST = re.compile(r"(^|\.)(amazonaws\.com|googleapis\.com|core\.windows\.net|r2\.dev|digitaloceanspaces\.com|"
                       r"wasabisys\.com|backblazeb2\.com)$")
JUNK_TLD = frozenset("cfd cyou homes sbs icu bond buzz rest monster quest click top xyz lol autos boats mom beauty "
                     "pics".split())
LOOKUP_HOST = re.compile(r"phone|lookup|caller|whocall|reverse|spamcall|numberinfo")


def junk(url: str) -> bool:
    """A page that lists phone numbers for their own sake: a storage bucket, a throwaway domain, a lookup site."""
    host = nap.domain(url)
    if not host:
        return True
    if JUNK_HOST.search(host) or host.rsplit(".", 1)[-1] in JUNK_TLD:
        return True
    return bool(LOOKUP_HOST.search(host))


def shows_ours(hit: dict, truth: dict) -> str:
    """What on a listing ties it to the business: "phone", "site" or "place" (one of the service area's towns or
    counties); "" when it shows none of them."""
    text = " ".join(str(hit.get(k) or "") for k in ("url", "title", "snippet"))
    d = nap.phone_digits(truth.get("phone", ""))
    if d and any(nap.phone_digits(m) == d for m in PHONE_RX.findall(text)):
        return "phone"
    own = nap.domain(truth.get("website", ""))
    if own and own in text.lower():
        return "site"
    flat = " %s " % re.sub(r"[^a-z0-9]+", " ", text.lower())
    for place in truth.get("places") or []:
        p = re.sub(r"[^a-z0-9]+", " ", str(place).lower()).strip()
        if len(p) >= 4 and " %s " % p in flat:
            return "place"
    return ""


def _row(r: dict) -> dict:
    text = "%s %s" % (r.get("title", ""), r.get("snippet", ""))
    phone = PHONE_RX.search(text)
    return {"url": r.get("link", ""), "title": r.get("title", ""), "snippet": r.get("snippet", "")[:200],
            "phone": phone.group(0) if phone else ""}


def audit(serp, truth: dict, directories=None, include_phone_search: bool = True) -> dict:
    """truth: name, phone, website, address, hide_address. Returns per-directory rows and a summary."""
    name = truth.get("name", "")
    rows, stopped = [], ""
    for label, domain, why in directories or DIRECTORIES:
        if domain.startswith("google.com/maps"):
            continue
        if stopped:
            rows.append({"directory": label, "status": "not checked", "why": why})
            continue
        try:
            ans = serp.google('site:%s "%s"' % (domain, name), num=5)
        except SearchBudget as exc:
            stopped = str(exc)[:120]
            rows.append({"directory": label, "status": "not checked", "why": why})
            continue
        except SearchError as exc:
            rows.append({"directory": label, "status": "error", "error": str(exc)[:120], "why": why})
            continue
        hits = [_row(r) for r in (ans.get("organic_results") or [])]
        best = next((h for h in hits if nap.name_similarity(h["title"].split("|")[0].split(" - ")[0], name) >= 0.6), None)
        if not best:
            rows.append({"directory": label, "status": "not found", "why": why})
            continue
        listed_as = best["title"].split("|")[0].split(" - ")[0].strip()
        if nap.name_similarity(listed_as, name) < SURE_NAME and not shows_ours(best, truth):
            rows.append({"directory": label, "status": "not found", "why": why, "url": best["url"],
                         "similar": listed_as})
            continue
        listing = {"name": listed_as, "phone": best["phone"]}
        issues = nap.consistency(listing, truth)
        rows.append({"directory": label, "status": "inconsistent" if issues else "listed", "url": best["url"],
                     "issues": issues, "why": why})
    stray, junk_n = [], 0
    if include_phone_search and truth.get("phone") and not stopped:
        d = nap.phone_digits(truth["phone"])
        own = nap.domain(truth.get("website", ""))
        q = '"%s-%s-%s"' % (d[:3], d[3:6], d[6:]) + (" -site:%s" % own if own else "")
        try:
            ans = serp.google(q, num=10)
            for r in ans.get("organic_results") or []:
                h = _row(r)
                if junk(h["url"]):
                    junk_n += 1
                    continue
                title_name = h["title"].split("|")[0].split(" - ")[0]
                if nap.name_similarity(title_name, truth.get("name", "")) < 0.6:
                    stray.append({"url": h["url"], "title": h["title"],
                                  "why": "prints our phone under another name (an old name or a duplicate listing)"})
        except (SearchBudget, SearchError):
            pass
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in ("listed", "inconsistent", "not found", "error", "not checked")}
    return {"rows": rows, "stray": stray, "stray_junk": junk_n, "counts": counts, "stopped": stopped,
            "aggregators": AGGREGATORS, "searches": len(rows) + (1 if include_phone_search else 0)}


def summary(result: dict) -> list[str]:
    c = result["counts"]
    lines = ["Listed and consistent on %d directories, inconsistent on %d, not found on %d"
             % (c["listed"], c["inconsistent"], c["not found"])]
    for r in result["rows"]:
        if r["status"] == "inconsistent":
            lines.append("%s: %s" % (r["directory"], "; ".join(r["issues"])))
    missing = [r["directory"] for r in result["rows"] if r["status"] == "not found"]
    if missing:
        lines.append("Not found (check by hand, then claim or create): %s" % ", ".join(missing))
    for r in result["rows"]:
        if r["status"] == "not found" and r.get("similar"):
            lines.append("%s: '%s' is a similar name that shows none of our phone, site or towns, so it is likely "
                         "another business (check by hand): %s" % (r["directory"], r["similar"], r.get("url", "")))
    for s in result["stray"][:5]:
        lines.append("Our phone appears under another name: %s" % s["url"])
    if result.get("stray_junk"):
        n = int(result["stray_junk"])
        lines.append("%d phone lookup page%s also print%s our phone; such pages print every number they find, so "
                     "there is nothing to fix there." % (n, "" if n == 1 else "s", "s" if n == 1 else ""))
    lines.append("Check by hand at the data aggregators: %s" % ", ".join(result["aggregators"]))
    return lines
