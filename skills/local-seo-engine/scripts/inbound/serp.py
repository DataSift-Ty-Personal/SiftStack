"""A small SerpApi client for the inbound team: Google Maps results at a map point (the rank grid),
a place's public reviews, plain Google results (citations, competitors) and the Ads Transparency
Center.

Portable: standard library plus requests, no SiftStack imports (the community skills carry this file).

Three things it does that a bare request does not:
- It counts every paid search through on_search(engine, usd) before it is made, so the caller's cap
  is checked first and a run can never overspend (raise SearchBudget from the callback to stop).
- It keeps answers on disk for cache_hours, so a retry or a re-render of the same grid never pays
  twice. SerpApi's own one-hour cache is free as well; ours outlives it.
- It reads SerpApi's error answers (some arrive as HTTP 200 with an "error" field): an account out
  of searches raises SearchBudget, a bad key raises SearchError, and "no results" is an empty answer,
  never a failure.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

import requests

ENDPOINT = "https://serpapi.com/search.json"
LINK_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
_REAL: dict[str, str] = {}


def _google_host(host: str) -> bool:
    h = (host or "").lower().removeprefix("www.")
    return h == "google.com" or h.startswith("google.")


def google_card(url: str) -> bool:
    """A Google address that is no one's page: a business card or viewer inside an AI answer, a Maps or a search
    link. Never a source to count or to ask for a link."""
    pu = urlparse(url or "")
    return _google_host(pu.netloc) and not pu.path.startswith("/goto")


def real_url(url: str, *, http=None, timeout: float = 10.0) -> str:
    """The page behind a Google redirect link (google.com/goto?url=...), read from the redirect's Location header
    without loading the page; the url itself when it is no redirect; "" when Google does not say. Live 2026-12-08:
    Google's AI Mode cites every source through such a link, so every cited site read as google.com."""
    pu = urlparse(url or "")
    if not (_google_host(pu.netloc) and pu.path.startswith("/goto")):
        return url
    if url in _REAL:
        return _REAL[url]
    try:
        r = (http or requests).get(url, allow_redirects=False, timeout=timeout, headers={"User-Agent": LINK_UA})
        loc = str(r.headers.get("location") or r.headers.get("Location") or "")
    except requests.RequestException:
        loc = ""
    lp = urlparse(loc)
    _REAL[url] = loc if lp.scheme in ("http", "https") and lp.netloc and not _google_host(lp.netloc) else ""
    return _REAL[url]
USD_PER_SEARCH = 0.01        # the plan's effective price; set per install with SERPAPI_USD
NO_RESULTS = ("hasn't returned any results", "has not returned any results", "no results")


class SearchError(RuntimeError):
    """A search that could not be made (a bad key, a bad parameter, SerpApi down)."""


class SearchBudget(RuntimeError):
    """A search the budget refused, or an account out of searches. Stop the run, keep the answers."""


class SerpApi:
    def __init__(self, key: str | None = None, *, cache_dir: str | Path | None = None,
                 cache_hours: float = 12.0, on_search: Callable[[str, float], None] | None = None,
                 timeout: float = 60.0, session: requests.Session | None = None,
                 usd_per_search: float | None = None):
        self.key = (key if key is not None else os.environ.get("SERPAPI_KEY", "")).strip()
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.cache_hours = float(cache_hours)
        self.on_search = on_search
        self.timeout = timeout
        self.http = session or requests.Session()
        self.usd = float(usd_per_search if usd_per_search is not None
                         else os.environ.get("SERPAPI_USD") or USD_PER_SEARCH)
        self.paid = 0          # searches paid for by this client
        self.cached = 0        # answers served from the disk cache

    # ---- plumbing -------------------------------------------------------------------------------
    def ready(self) -> bool:
        return bool(self.key)

    def _cache_path(self, params: dict) -> Path | None:
        if not self.cache_dir:
            return None
        blob = json.dumps({k: params[k] for k in sorted(params) if k != "api_key"}, sort_keys=True)
        return self.cache_dir / ("%s.json" % hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32])

    def _cached(self, params: dict) -> dict | None:
        p = self._cache_path(params)
        if not p or not p.exists():
            return None
        if time.time() - p.stat().st_mtime > self.cache_hours * 3600:
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _keep(self, params: dict, answer: dict) -> None:
        p = self._cache_path(params)
        if not p:
            return
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(answer), encoding="utf-8")
            tmp.replace(p)
        except OSError:
            pass

    def search(self, params: dict, *, fresh: bool = False) -> dict:
        """One SerpApi search. Raises SearchBudget or SearchError; returns the answer otherwise."""
        params = {k: v for k, v in params.items() if v not in (None, "")}
        if not fresh:
            hit = self._cached(params)
            if hit is not None:
                self.cached += 1
                return hit
        if not self.key:
            raise SearchError("no SerpApi key (set SERPAPI_KEY)")
        engine = str(params.get("engine") or "google")
        if self.on_search:
            self.on_search(engine, self.usd)          # may raise SearchBudget: nothing is paid
        r = None
        for attempt in (1, 2):   # a dropped connection or a timeout is tried once more (SerpApi bills no failed search)
            try:
                r = self.http.get(ENDPOINT, params=dict(params, api_key=self.key), timeout=self.timeout)
                break
            except (requests.ConnectionError, requests.Timeout) as exc:
                if attempt == 2:
                    raise SearchError("SerpApi unreachable: %s" % str(exc)[:160]) from exc
                time.sleep(3)
            except requests.RequestException as exc:
                raise SearchError("SerpApi unreachable: %s" % str(exc)[:160]) from exc
        try:
            answer = r.json()
        except ValueError:
            raise SearchError("SerpApi answered HTTP %s with no JSON" % r.status_code)
        err = str(answer.get("error") or "")
        low = err.lower()
        if err and any(s in low for s in NO_RESULTS):
            answer.setdefault("search_information", {})["empty"] = True
        elif ("run out of searches" in low) or ("plan" in low and "limit" in low) or r.status_code == 429:
            raise SearchBudget("SerpApi refused the search: %s" % err[:160])
        elif err or r.status_code >= 400:
            raise SearchError("SerpApi error (HTTP %s): %s" % (r.status_code, err[:200] or r.text[:200]))
        self.paid += 1
        self._keep(params, answer)
        return answer

    # ---- engines --------------------------------------------------------------------------------
    def maps(self, q: str, lat: float, lng: float, zoom: int = 13, start: int = 0,
             hl: str = "en", gl: str = "us", fresh: bool = False) -> dict:
        """Google Maps results as a searcher at (lat, lng) sees them: the rank grid's one call.
        local_results carry position, title, place_id, data_id, data_cid, rating, reviews, type,
        types, address, phone, website, gps_coordinates."""
        return self.search({"engine": "google_maps", "type": "search", "q": q,
                            "ll": "@%.6f,%.6f,%dz" % (lat, lng, int(zoom)), "start": start or None,
                            "hl": hl, "gl": gl}, fresh=fresh)

    def place(self, place_id: str, hl: str = "en", fresh: bool = False) -> dict:
        """One place's full listing (place_results): categories, hours, reviews count, rating."""
        return self.search({"engine": "google_maps", "type": "place", "place_id": place_id, "hl": hl},
                           fresh=fresh)

    def reviews(self, data_id: str = "", place_id: str = "", sort_by: str = "newestFirst",
                next_page_token: str = "", hl: str = "en", fresh: bool = True) -> dict:
        """A place's public reviews, newest first. Fresh by default: new reviews are the point."""
        return self.search({"engine": "google_maps_reviews", "data_id": data_id or None,
                            "place_id": place_id or None, "sort_by": sort_by,
                            "next_page_token": next_page_token or None, "hl": hl}, fresh=fresh)

    def google(self, q: str, location: str = "", num: int = 10, gl: str = "us", hl: str = "en",
               start: int = 0, fresh: bool = False) -> dict:
        """Plain Google results (organic, local pack, ads, AI overview when shown)."""
        return self.search({"engine": "google", "q": q, "location": location or None, "num": num,
                            "gl": gl, "hl": hl, "start": start or None}, fresh=fresh)

    def ads_transparency(self, text: str = "", advertiser_id: str = "", region: str = "2840",
                         fresh: bool = False) -> dict:
        """Google Ads Transparency Center: the ads an advertiser runs (region 2840 is the US)."""
        return self.search({"engine": "google_ads_transparency_center", "text": text or None,
                            "advertiser_id": advertiser_id or None, "region": region}, fresh=fresh)


def local_results(answer: dict) -> list[dict]:
    """The ranked places in a google_maps answer. A search that lands on one place returns it as
    place_results with no list; that one place is rank 1."""
    rows = answer.get("local_results")
    if isinstance(rows, list):
        return rows
    place = answer.get("place_results")
    if isinstance(place, dict) and place:
        return [dict(place, position=1)]
    return []
