"""Doorway page check: are the site's city or neighborhood pages the same page with the place name
swapped? Google's spam policies call that a doorway and demote the whole set.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

Method: each page's visible text becomes a set of overlapping five-word runs (shingles) after every
place name and number is masked; two pages that share more than `threshold` of their runs (Jaccard)
are near duplicates. A page also needs real local substance to stand on its own, counted as local
facts: distinct numbers, named local places and process words (court, trustee, county office) that
the other pages do not share.
"""
from __future__ import annotations

import hashlib
import re

WORD = re.compile(r"[a-z0-9']+")
NUMBER = re.compile(r"\b\d[\d,.]*\b")
THIN_WORDS = 300


def words(text: str) -> list[str]:
    return WORD.findall((text or "").lower())


def masked(text: str, places: list[str]) -> str:
    """The text with every place name and number replaced, so a city swap reads as identical."""
    s = (text or "").lower()
    for p in sorted({x.lower() for x in places if x}, key=len, reverse=True):
        s = re.sub(r"\b%s\b" % re.escape(p), " placename ", s)
    return NUMBER.sub(" num ", s)


def shingles(text: str, k: int = 5) -> set[int]:
    w = words(text)
    if len(w) < k:
        return {int(hashlib.md5(" ".join(w).encode()).hexdigest()[:12], 16)} if w else set()
    return {int(hashlib.md5(" ".join(w[i:i + k]).encode()).hexdigest()[:12], 16) for i in range(len(w) - k + 1)}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if (a or b) else 0.0


# One doorway threshold for the weekly site audit and for a new page draft (inbound/content.py), so a
# draft that passes is never flagged by the next audit.
DOORWAY = 0.5


def near_duplicates(pages: dict[str, str], places: list[str], threshold: float = DOORWAY) -> list[dict]:
    """Pairs of pages whose masked text overlaps above threshold, most similar first."""
    sh = {u: shingles(masked(t, places)) for u, t in pages.items()}
    urls = sorted(sh)
    out = []
    for i, a in enumerate(urls):
        for b in urls[i + 1:]:
            s = jaccard(sh[a], sh[b])
            if s >= threshold:
                out.append({"a": a, "b": b, "similarity": round(s, 3)})
    return sorted(out, key=lambda d: -d["similarity"])


def local_facts(text: str, places: list[str], shared: set[str] | None = None) -> dict:
    """How much a page says that is specific to its place: distinct numbers and the named places,
    landmarks and offices it mentions that the other pages do not (shared is what every page says)."""
    low = (text or "").lower()
    nums = {n for n in NUMBER.findall(low) if len(n.replace(",", "")) >= 2}
    named = {p.lower() for p in places if p and re.search(r"\b%s\b" % re.escape(p.lower()), low)}
    process = set(re.findall(r"\b(chancery court|probate court|clerk and master|register of deeds|trustee|"
                             r"county clerk|codes enforcement|property assessor|tax sale|school district|"
                             r"zip code \d{5}|\d{5})\b", low))
    facts = (nums | named | process) - (shared or set())
    return {"numbers": len(nums), "places": sorted(named), "process_terms": sorted(process),
            "unique_facts": len(facts)}


def review(pages: dict[str, str], places: list[str], threshold: float = DOORWAY) -> dict:
    """The doorway verdict for a set of location pages: near-duplicate pairs, thin pages, and pages
    with too little local substance. A clean set has no pairs, no thin pages and five or more unique
    local facts on every page."""
    dups = near_duplicates(pages, places, threshold)
    counts = {u: len(words(t)) for u, t in pages.items()}
    # What every page says is not unique to any of them; with one page there is nothing to compare,
    # so its own places and process terms all count as its local facts.
    every = None
    if len(pages) > 1:
        for t in pages.values():
            f = local_facts(t, places)
            keys = set(f["places"]) | set(f["process_terms"])
            every = keys if every is None else every & keys
    facts = {u: local_facts(t, places, every or set()) for u, t in pages.items()}
    thin = sorted(u for u, n in counts.items() if n < THIN_WORDS)
    weak = sorted(u for u, f in facts.items() if f["unique_facts"] < 5)
    return {"pages": len(pages), "near_duplicates": dups, "thin": thin, "weak_local": weak,
            "words": counts, "facts": facts,
            "verdict": "doorway risk" if dups or len(weak) > len(pages) / 2 else
                       ("needs local substance" if weak or thin else "clean")}
