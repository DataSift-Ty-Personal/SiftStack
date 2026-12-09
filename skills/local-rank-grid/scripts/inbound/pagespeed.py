"""PageSpeed Insights: Google's lab scores for a page and, where Chrome has enough visits, the real
users' Core Web Vitals (the field data Google actually ranks on).

Portable: standard library plus requests, no SiftStack imports (the community skills carry this file).

Works without a key at a low rate; PAGESPEED_API_KEY (a free Google Cloud key) raises the quota. One
call per page per strategy (mobile is what counts for local searches).
"""
from __future__ import annotations

import os
import time

import requests

API = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
FIELD = {"LARGEST_CONTENTFUL_PAINT_MS": ("LCP", 2500, 4000, "ms"),
         "INTERACTION_TO_NEXT_PAINT": ("INP", 200, 500, "ms"),
         "CUMULATIVE_LAYOUT_SHIFT_SCORE": ("CLS", 10, 25, "x100")}


def run(url: str, strategy: str = "mobile", key: str | None = None, session: requests.Session | None = None,
        categories=("performance", "seo", "accessibility", "best-practices"), retries: int = 2) -> dict:
    http = session or requests.Session()
    params = [("url", url), ("strategy", strategy)] + [("category", c) for c in categories]
    k = key if key is not None else os.environ.get("PAGESPEED_API_KEY", "")
    if k:
        params.append(("key", k))
    for attempt in range(retries + 1):
        r = http.get(API, params=params, timeout=120)
        if r.status_code == 429 and attempt < retries:
            time.sleep(10 * (attempt + 1))
            continue
        if r.status_code != 200:
            return {"url": url, "error": "PageSpeed answered HTTP %s" % r.status_code}
        return digest(url, r.json())
    return {"url": url, "error": "PageSpeed kept refusing (rate limit)"}


def digest(url: str, j: dict) -> dict:
    """The few numbers worth reading from a PageSpeed answer, plus plain verdicts."""
    lh = j.get("lighthouseResult") or {}
    cats = lh.get("categories") or {}
    audits = lh.get("audits") or {}
    out = {"url": url, "scores": {k: round((v.get("score") or 0) * 100) for k, v in cats.items()},
           "lab": {}, "field": {}, "verdicts": []}
    for aid, name in (("largest-contentful-paint", "LCP"), ("cumulative-layout-shift", "CLS"),
                      ("total-blocking-time", "TBT"), ("speed-index", "Speed index")):
        a = audits.get(aid) or {}
        if a.get("displayValue"):
            out["lab"][name] = a["displayValue"]
    metrics = ((j.get("loadingExperience") or {}).get("metrics")) or {}
    for key, (name, good, poor, unit) in FIELD.items():
        m = metrics.get(key) or {}
        p = m.get("percentile")
        if p is None:
            continue
        verdict = "good" if p <= good else ("needs improvement" if p <= poor else "poor")
        shown = ("%.2f" % (p / 100.0)) if unit == "x100" else ("%d ms" % p)
        out["field"][name] = {"p75": shown, "verdict": verdict}
        if verdict != "good":
            out["verdicts"].append("real visitors see %s at %s (%s)" % (name, shown, verdict))
    perf = out["scores"].get("performance")
    if perf is not None and perf < 50:
        out["verdicts"].append("mobile performance score %d of 100" % perf)
    if not out["field"]:
        out["verdicts"].append("not enough Chrome visits for real-user data; the lab scores stand in")
    return out
