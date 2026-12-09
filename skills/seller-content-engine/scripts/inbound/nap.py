"""Name, address and phone (NAP): normalize them and decide whether a listing is the business.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

Used by the rank grid (which result is us), the citation audit (does a directory list us the same
way the website does) and the site audit (does every page print the same phone). A match is decided
by the strongest key present: the Google place id or CID, then the phone, then the website's domain,
then the name. A name alone is a weak match and is reported as such, never as proof.
"""
from __future__ import annotations

import difflib
import re
from urllib.parse import urlparse

LEGAL = {"llc", "inc", "incorporated", "co", "company", "corp", "corporation", "ltd", "pllc", "lp", "llp"}
STOP = {"the", "of", "and", "a"}
SUFFIX = {
    "street": "st", "str": "st", "avenue": "ave", "av": "ave", "road": "rd", "drive": "dr", "lane": "ln",
    "court": "ct", "circle": "cir", "boulevard": "blvd", "highway": "hwy", "parkway": "pkwy", "place": "pl",
    "terrace": "ter", "trail": "trl", "way": "way", "pike": "pike", "square": "sq", "suite": "unit",
    "ste": "unit", "apt": "unit", "apartment": "unit", "#": "unit", "building": "bldg", "floor": "fl",
}
DIRECTION = {"north": "n", "south": "s", "east": "e", "west": "w", "northeast": "ne", "northwest": "nw",
             "southeast": "se", "southwest": "sw"}


def phone_digits(value: str) -> str:
    """The ten-digit US number, or '' when there is none. A leading 1 is dropped."""
    d = re.sub(r"\D", "", value or "")
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    return d if len(d) == 10 else ""


def pretty_phone(value: str) -> str:
    d = phone_digits(value)
    return "(%s) %s-%s" % (d[:3], d[3:6], d[6:]) if d else ""


def e164(value: str) -> str:
    d = phone_digits(value)
    return "+1" + d if d else ""


def name_key(value: str) -> str:
    s = (value or "").lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    toks = [t for t in s.split() if t not in LEGAL]
    return " ".join(toks)


def name_tokens(value: str) -> set[str]:
    return {t for t in name_key(value).split() if t not in STOP}


def name_similarity(a: str, b: str) -> float:
    """0 to 1: the better of token overlap and character similarity on the normalized names."""
    ka, kb = name_key(a), name_key(b)
    if not ka or not kb:
        return 0.0
    ta, tb = name_tokens(a), name_tokens(b)
    jac = len(ta & tb) / len(ta | tb) if (ta | tb) else 0.0
    return max(jac, difflib.SequenceMatcher(None, ka, kb).ratio())


def domain(url: str) -> str:
    """The site's host without www (and without a port), lowercase: 'example.com'."""
    u = (url or "").strip()
    if not u:
        return ""
    if "://" not in u:
        u = "http://" + u
    host = (urlparse(u).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def address_key(value: str) -> str:
    """A comparable street line: lowercase, suffixes and directions abbreviated, punctuation out,
    unit markers made one word ('Suite 200' and '#200' both become 'unit 200')."""
    s = (value or "").lower().replace("#", " # ")
    s = re.sub(r"[.,]", " ", s)
    out = []
    for t in s.split():
        t = SUFFIX.get(t, t)
        t = DIRECTION.get(t, t)
        out.append(t)
    return re.sub(r"\s+", " ", " ".join(out)).strip()


def zip5(value: str) -> str:
    m = re.search(r"\b(\d{5})(?:-\d{4})?\b", value or "")
    return m.group(1) if m else ""


def same_street(a: str, b: str) -> bool:
    """The same house number and street name (units ignored)."""
    ka, kb = address_key(a), address_key(b)
    na, nb = re.match(r"^(\d+)\s+(.*)$", ka), re.match(r"^(\d+)\s+(.*)$", kb)
    if not na or not nb or na.group(1) != nb.group(1):
        return False
    sa = re.split(r"\bunit\b", na.group(2))[0].strip()
    sb = re.split(r"\bunit\b", nb.group(2))[0].strip()
    return sa == sb or difflib.SequenceMatcher(None, sa, sb).ratio() >= 0.9


def match(listing: dict, truth: dict) -> dict:
    """Is this listing the business? listing and truth use keys name, phone, website, address,
    place_id, cid. Returns {'is_us': bool, 'by': key or '', 'strength': 'strong'|'weak'|'', and
    per-field verdicts}. A strong key that disagrees (a different place id) means not us, even
    when the names agree."""
    out = {"is_us": False, "by": "", "strength": "", "fields": {}}
    for key in ("place_id", "cid"):
        a, b = str(listing.get(key) or ""), str(truth.get(key) or "")
        if a and b:
            out["fields"][key] = a == b
            if a == b:
                out.update(is_us=True, by=key, strength="strong")
                return out
            return out          # a different Google id is a different business
    pa, pb = phone_digits(listing.get("phone", "")), phone_digits(truth.get("phone", ""))
    if pa and pb:
        out["fields"]["phone"] = pa == pb
    da, db = domain(listing.get("website", "")), domain(truth.get("website", ""))
    if da and db:
        out["fields"]["website"] = da == db
    ns = name_similarity(listing.get("name", ""), truth.get("name", ""))
    out["fields"]["name"] = round(ns, 3)
    if pa and pb and pa == pb:
        out.update(is_us=True, by="phone", strength="strong")
    elif da and db and da == db:
        out.update(is_us=True, by="website", strength="strong")
    elif ns >= 0.92 and not (pa and pb and pa != pb):
        out.update(is_us=True, by="name", strength="weak")
    return out


def consistency(listing: dict, truth: dict) -> list[str]:
    """How a directory listing differs from the business's own NAP, in plain words (empty when it
    agrees). Used by the citation audit; a hidden address on a service area business is fine."""
    issues = []
    if listing.get("name") and name_similarity(listing["name"], truth.get("name", "")) < 0.85:
        issues.append("the name reads '%s'" % listing["name"])
    if listing.get("phone"):
        if phone_digits(listing["phone"]) != phone_digits(truth.get("phone", "")):
            issues.append("the phone reads %s" % (pretty_phone(listing["phone"]) or listing["phone"]))
    if listing.get("website") and truth.get("website"):
        if domain(listing["website"]) != domain(truth["website"]):
            issues.append("the website is %s" % domain(listing["website"]))
    if listing.get("address") and truth.get("address") and not truth.get("hide_address"):
        if not same_street(listing["address"], truth["address"]):
            issues.append("the address reads '%s'" % listing["address"])
    return issues
