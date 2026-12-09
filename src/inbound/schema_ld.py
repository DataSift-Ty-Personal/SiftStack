"""Structured data (JSON-LD) for a home buying company's website: the business, its service, its
service area, and FAQ blocks; plus a validator for what a page already carries.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

Rules this file follows (schema.org and Google's structured data guidelines):
- A service area business that hides its address on Google shows no street address in markup either;
  it names its areaServed (cities, counties) instead. A storefront gives the full PostalAddress and geo.
- No aggregateRating on the business's own markup: Google does not show self-serving review stars for
  LocalBusiness or Organization, and markup that does not match what the page shows is a spam signal.
- Every URL absolute, the phone in international form, sameAs only for profiles the business owns.
"""
from __future__ import annotations

import json
import re

DEFAULT_TYPE = "LocalBusiness"     # a cash home buyer is not a RealEstateAgent; set "@type" per install


def _place(name: str, kind: str = "City", state: str = "") -> dict:
    d = {"@type": kind, "name": name}
    if state and kind in ("City", "AdministrativeArea"):
        d["containedInPlace"] = {"@type": "State", "name": state}
    return d


def area_served(cities: list[str] | None = None, counties: list[str] | None = None, state: str = "") -> list[dict]:
    out = [_place(c, "City", state) for c in (cities or []) if c]
    for c in counties or []:
        if c:
            name = c if c.lower().endswith("county") else "%s County" % c
            out.append(_place(name, "AdministrativeArea", state))
    return out


def business(profile: dict) -> dict:
    """The business's own LocalBusiness node from an inbound profile (see profile.py for the keys)."""
    b = profile.get("business") or {}
    area = profile.get("service_area") or {}
    node: dict = {"@context": "https://schema.org", "@type": b.get("schema_type") or DEFAULT_TYPE,
                  "@id": (b.get("site", "").rstrip("/") + "/#business") if b.get("site") else None,
                  "name": b.get("name"), "url": b.get("site"), "telephone": _e164(b.get("phone", "")),
                  "email": b.get("public_email") or None, "description": b.get("description") or None,
                  "image": b.get("image") or None, "logo": b.get("logo") or None,
                  "areaServed": area_served(area.get("cities"), area.get("counties"), area.get("state", "")) or None,
                  "sameAs": [u for u in (b.get("same_as") or []) if u] or None,
                  "foundingDate": str(b["founded"]) if b.get("founded") else None,
                  "makesOffer": {"@type": "Offer", "itemOffered": {
                      "@type": "Service", "name": b.get("service_name") or "Cash offer for your house",
                      "serviceType": "Home buying"}}}
    addr = b.get("address") or {}
    if addr and not b.get("service_area_business", True):
        node["address"] = {"@type": "PostalAddress", "streetAddress": addr.get("street"),
                           "addressLocality": addr.get("city"), "addressRegion": addr.get("state"),
                           "postalCode": addr.get("zip"), "addressCountry": "US"}
        if b.get("lat") and b.get("lng"):
            node["geo"] = {"@type": "GeoCoordinates", "latitude": b["lat"], "longitude": b["lng"]}
    elif addr.get("city"):
        # A service area business may still say which city it is based in, never the street.
        node["address"] = {"@type": "PostalAddress", "addressLocality": addr.get("city"),
                           "addressRegion": addr.get("state"), "addressCountry": "US"}
    if b.get("hours"):
        node["openingHoursSpecification"] = b["hours"]
    return _prune(node)


def service(profile: dict, name: str, description: str, url: str, places: list[str] | None = None) -> dict:
    """A Service node for one service page (for example 'Sell an inherited house as-is')."""
    b = profile.get("business") or {}
    area = profile.get("service_area") or {}
    return _prune({"@context": "https://schema.org", "@type": "Service", "name": name,
                   "description": description, "url": url, "serviceType": "Home buying",
                   "provider": {"@id": (b.get("site", "").rstrip("/") + "/#business") if b.get("site") else None,
                                "name": b.get("name")},
                   "areaServed": area_served(places or area.get("cities"), None if places else area.get("counties"),
                                             area.get("state", ""))})


def faq(pairs: list[tuple[str, str]]) -> dict:
    """An FAQPage node. Google shows FAQ rich results only for a few authoritative sites now, but the
    markup still states the answers plainly for search engines and AI answers that read it."""
    return {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q.strip(),
                            "acceptedAnswer": {"@type": "Answer", "text": a.strip()}}
                           for q, a in pairs if q and a]}


def breadcrumbs(items: list[tuple[str, str]]) -> dict:
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u}
                                for i, (n, u) in enumerate(items)]}


def script_tag(node: dict | list) -> str:
    return '<script type="application/ld+json">\n%s\n</script>' % json.dumps(node, indent=2, ensure_ascii=False)


def extract(html: str) -> tuple[list[dict], list[str]]:
    """Every JSON-LD block in a page: (nodes, errors). @graph wrappers are flattened."""
    nodes, errors = [], []
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
                         html or "", re.S | re.I):
        raw = m.group(1).strip()
        try:
            data = json.loads(raw)
        except ValueError as exc:
            errors.append("a JSON-LD block does not parse (%s)" % str(exc)[:80])
            continue
        for d in (data if isinstance(data, list) else [data]):
            if isinstance(d, dict) and isinstance(d.get("@graph"), list):
                nodes.extend(x for x in d["@graph"] if isinstance(x, dict))
            elif isinstance(d, dict):
                nodes.append(d)
    return nodes, errors


def types_of(nodes: list[dict]) -> list[str]:
    out = []
    for n in nodes:
        t = n.get("@type")
        out.extend(t if isinstance(t, list) else [t] if t else [])
    return [str(t) for t in out]


def check(nodes: list[dict], profile: dict | None = None) -> list[str]:
    """Problems with a page's structured data, as plain sentences (empty is clean)."""
    out = []
    b = (profile or {}).get("business") or {}
    biz = [n for n in nodes if any(t in ("LocalBusiness", "RealEstateAgent", "Organization", "ProfessionalService",
                                          "HomeAndConstructionBusiness") for t in types_of([n]))]
    if not biz:
        out.append("no LocalBusiness or Organization markup")
    for n in biz:
        if not n.get("name"):
            out.append("the business markup has no name")
        tel = str(n.get("telephone") or "")
        if b.get("phone") and tel and re.sub(r"\D", "", tel)[-10:] != re.sub(r"\D", "", b["phone"])[-10:]:
            out.append("the markup phone %s is not the business phone" % tel)
        if n.get("aggregateRating"):
            out.append("self-serving aggregateRating on the business markup (Google ignores it; remove it)")
        addr = n.get("address") or {}
        if b.get("service_area_business") and isinstance(addr, dict) and addr.get("streetAddress"):
            out.append("a service area business shows a street address in its markup")
        for k in ("url", "logo", "image"):
            v = n.get(k)
            if isinstance(v, str) and v and not v.startswith("http"):
                out.append("the markup %s is not an absolute URL" % k)
    return out


def _e164(phone: str) -> str | None:
    d = re.sub(r"\D", "", phone or "")
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    return "+1-%s-%s-%s" % (d[:3], d[3:6], d[6:]) if len(d) == 10 else None


def _prune(v):
    if isinstance(v, dict):
        return {k: _prune(x) for k, x in v.items() if x not in (None, "", [], {})}
    if isinstance(v, list):
        return [_prune(x) for x in v if x not in (None, "", [], {})]
    return v
