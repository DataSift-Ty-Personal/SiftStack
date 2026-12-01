#!/usr/bin/env python
"""The County List Playbook, saved in SiftStack: every county's Doors per Deal and first-to-market sources.

Ty, 2026-12-01: "on the onboarding process for users, we have all the data, at least a baseline save, and
that we will do further research on where the actual first-to-market data lies for users ... make sure that
we have this data fully cached on all of Doors per Deal for SiftStack."

learn.datasift.ai/county-list-playbook is built from four files per state, and until this module every
SiftStack reader fetched them live with no copy anywhere: a site change, an outage or an offline machine
left onboarding, the live ladder and the ladder check with nothing. Now the whole data set ships in
data/county_playbook/ (every county, every family) and every read goes through here.

    python src/county_playbook.py status                        # what is saved, and how old
    python src/county_playbook.py show --county "Knox, TN"      # the county's page, in the terminal
    python src/county_playbook.py save --county "Knox, TN"      # the onboarding save (four files a county)
    python src/county_playbook.py check --county "Knox, TN"     # open each source link once, note what answers
    python src/county_playbook.py refresh [--state 47]          # pull the live files into the local cache
    python src/county_playbook.py refresh --baseline            # maintainers: rewrite data/county_playbook
    python src/county_playbook.py verify                        # the saved copy is whole and matches its hashes

WHAT IS SAVED (data/county_playbook/, gzipped, about 8 MB for all 3,144 counties):
  index.json.gz        the page's own index: each county's name and state, each state's foreclosure and tax
                       routing and records law, the record types and their marketing windows, the plans
  county/<st>.json.gz  each list scored on its own (the priority table), ZIPs, price bands, obituary supply,
                       and which record types SiftMap's provider data carries in the county
  capture/<st>.json.gz the market share ladder: the Work Order the page shows, every rung marginal
  ftm/<st>.json.gz     the first-to-market sources: the real offices, portals, phones and records-request
                       addresses for each county, each marked verified (a live page confirmed it) or verify
                       locally (researched, not confirmed)
  manifest.json        when it was taken, a hash per file, the coverage counts, the known caveats

WHERE A READ COMES FROM. Live first, so SiftStack shows what the page shows; the saved copy is the floor:
  1. the local cache, when it is under COUNTY_PLAYBOOK_MAX_AGE_HOURS (24) old
  2. learn.datasift.ai (a conditional request: an unchanged file costs no download), checked first: a
     file that lost counties against the saved copy is refused, never cached
  3. the local cache at any age, then the copy in data/county_playbook
COUNTY_PLAYBOOK_OFFLINE=1 skips the live read. Every read records where it came from (source()).

THE ONBOARDING SAVE writes four files a county into output/county_playbook/<fips>-<county>-<st>/:
  playbook.json     everything the playbook holds for the county, raw, with where each part came from
  playbook.md       the page's visible cards in words: overview, work order, obituary, first to market,
                    top ZIPs, price bands
  ftm_sources.csv   the first-to-market source sheet, in the columns the first-to-market chain's step 1
                    uses, plus the research columns this list is worked through with
  ftm_research.md   the research list: where each record type lives in this county, what is confirmed,
                    what to confirm first, and the record types nobody has found a source for yet
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path

SRC = Path(__file__).resolve().parent
ROOT = SRC.parent

SITE = "https://learn.datasift.ai"
PAGE_URL = SITE + "/county-list-playbook"
FAMILIES = ("county", "capture", "ftm")
FAMILY_URL = {"county": SITE + "/county-data/%s.json",
              "capture": SITE + "/capture-data/%s.json",
              "ftm": SITE + "/ftm-data/%s.json"}
FAMILY_ABOUT = {
    "county": "each list scored on its own, ZIPs, price bands, obituary supply, provider coverage by record type",
    "capture": "the market share ladder (the Work Order): each rung counts only the deals the rungs above missed",
    "ftm": "the first-to-market sources: offices, portals, phones, records-request addresses, verified or not",
}
URL_RX = re.compile(r"^https://learn\.datasift\.ai/(county|capture|ftm)-data/(\d{2})\.json(?:[?#].*)?$")
FIPS_RX = re.compile(r"^\d{5}$")
DATA_RX = re.compile(r'<script[^>]*\bid="data"[^>]*>(.*?)</script>', re.S)
USER_AGENT = "Mozilla/5.0 (compatible; SiftStack county_playbook)"
SHRINK_FLOOR = 0.9          # a live file listing fewer counties than 90% of the saved copy is refused
INDEX_MIN_COUNTIES = 3000   # the index has every U.S. county; a page carrying fewer is not the real index
INDEX_MIN_STATES = 50
TIMEOUT = 60

CANONICAL_TYPES = ("foreclosure", "tax_sale", "tax_delinquent", "probate", "eviction", "code_violation", "divorce")
TYPE_LABEL = {"foreclosure": "Foreclosure", "tax_sale": "Tax sale", "tax_delinquent": "Tax delinquent",
              "probate": "Probate", "eviction": "Eviction", "code_violation": "Code violation",
              "divorce": "Divorce", "condemnation": "Condemned property", "lien": "Liens and recorded documents",
              "records_request": "Records requests", "other": "Other signals"}
# The playbook's source labels vary by county ("Foreclosure (Lis Pendens / Complaint)", "Recorder / Register
# of Deeds - Lien & Deed Index ... lis pendens"), so a label is read in this order: records contacts, the
# recorder (it mentions lis pendens and trustee deeds but is a lien index), tax lien SALES, liens, then the
# record types. Measured over all 32,766 rows: under 1% land in "other" (sinkholes, permits, fire reports).
TYPE_RULES = (
    ("records_request", ("public records", "records request", "records coordinator", "foia")),
    ("lien", ("recorder", "register of deeds", "registry of deeds", "deed index", "land records")),
    ("tax_sale", ("tax lien sale", "tax lien certificate", "tax certificate", "certificate sale")),
    ("lien", ("lien",)),
    ("foreclosure", ("foreclos", "lis pendens", "notice of default", "trustee sale", "trustee's sale",
                     "substitute trustee", "notice of sale", "sheriff sale", "sheriff's sale",
                     "election and demand")),
    ("tax_sale", ("tax sale", "tax auction", "tax deed", "tax-defaulted", "tax defaulted")),
    ("tax_delinquent", ("tax delinquen", "delinquent tax", "delinquent roll", "pre-sale roll")),
    ("probate", ("probate", "estate", "heir")),
    ("eviction", ("eviction", "detainer", "landlord")),
    ("code_violation", ("code violation", "code enforcement")),
    ("condemnation", ("condemn", "unsafe", "demolition")),
    ("divorce", ("divorce", "dissolution", "domestic relations")),
)
GAP_VALUES = {"no_provider": "no provider sells it here", "unpriced": "SiftMap has some, unpriced",
              "low": "SiftMap's data is thin here"}
PROVEN = ("foreclosure", "probate", "tax_delinquent", "tax_sale")
PRIORITY_WORDS = {"A": "Pull first", "B": "Pull next", "C": "Pull last", "N": "Not a pull"}
LADDER_TIERS = {1: "the cheapest deals in the county, work these first",
                2: "keeps the volume coming at a fair price",
                3: "maximum market share, at a steep cost per new deal"}
SOURCE_COLUMNS = ["record_type", "priority", "data_type", "office", "url", "phone", "office_address",
                  "records_request", "access", "cadence", "cost", "intake_path", "verified", "link_check",
                  "last_checked", "research_status", "research_notes", "notes"]
LOGIN_WORDS = ("captcha", "recaptcha", "cf-chl", "cloudflare", "sign in", "log in", "login", "access denied",
               "subscribe", "subscription")


class PlaybookError(Exception):
    """A county or a file the playbook cannot supply."""


# --------------------------------------------------------------------------------------- where files live
def _home_or_output(sub: str) -> Path:
    data_dir = os.environ.get("AGENTS_DATA_DIR")
    if data_dir:
        return Path(data_dir) / "county_playbook" / sub if sub else Path(data_dir) / "county_playbook"
    if (ROOT / "src").is_dir() and (ROOT / "data").is_dir():
        base = ROOT / "output"
        return base / ("cache/county_playbook" if sub == "cache" else "county_playbook")
    base = Path.home() / "SiftStack"
    return base / ("cache/county_playbook" if sub == "cache" else "county_playbook")


def baseline_dir() -> Path:
    return Path(os.environ.get("COUNTY_PLAYBOOK_BASELINE") or (ROOT / "data" / "county_playbook"))


def cache_dir() -> Path:
    return Path(os.environ.get("COUNTY_PLAYBOOK_CACHE") or _home_or_output("cache"))


def out_dir() -> Path:
    return Path(os.environ.get("COUNTY_PLAYBOOK_OUT") or _home_or_output(""))


def offline() -> bool:
    return (os.environ.get("COUNTY_PLAYBOOK_OFFLINE") or "").strip().lower() in ("1", "true", "yes", "on")


def max_age_hours() -> float:
    try:
        return float(os.environ.get("COUNTY_PLAYBOOK_MAX_AGE_HOURS") or 24)
    except ValueError:
        return 24.0


# ------------------------------------------------------------------------------------------- small helpers
def _gz(raw: bytes) -> bytes:
    """gzip with no name and no timestamp, so the same file always compresses to the same bytes."""
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", compresslevel=9, fileobj=buf, mtime=0) as g:
        g.write(raw)
    return buf.getvalue()


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _today() -> str:
    return date.today().isoformat()


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _short(exc: BaseException) -> str:
    return (str(exc) or exc.__class__.__name__).replace("\n", " ")[:140]


def _st2(st2) -> str:
    s = str(st2).strip()
    if not s.isdigit() or len(s) > 2:
        raise PlaybookError("a state file is named by its two-digit FIPS code, not %r" % st2)
    return s.zfill(2)


def _int(v) -> str:
    if v is None or v == "":
        return "n/a"
    try:
        return "{:,}".format(int(round(float(v))))
    except (TypeError, ValueError):
        return str(v)


def _num(v, places: int = 1) -> str:
    if v is None or v == "":
        return "n/a"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if f >= 100:
        return "{:,}".format(int(round(f)))
    s = "%.*f" % (places, f)
    return s.rstrip("0").rstrip(".") if "." in s else s


def _money(v) -> str:
    if v is None or v == "":
        return "n/a"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return ("-$" if f < 0 else "$") + "{:,}".format(int(round(abs(f))))


def _cell(v) -> str:
    """A markdown table cell: no pipes, no line breaks."""
    return str("" if v is None else v).replace("|", "/").replace("\r", " ").replace("\n", " ").strip()


# ------------------------------------------------------------------------------------------------ HTTP
def _http_get(url: str, etag: str | None = None, timeout: int = TIMEOUT):
    """(status, body, headers). A 304 to a conditional request comes back as status 304, empty body."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json, text/html;q=0.9, */*;q=0.5"}
    if etag:
        headers["If-None-Match"] = etag
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(), {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return 304, b"", {k.lower(): v for k, v in (e.headers or {}).items()}
        raise


def index_from_page(page_html: str) -> tuple[dict, bytes]:
    """The page carries its index inline (a script tag with id "data"). Returns it parsed and as served."""
    m = DATA_RX.search(page_html or "")
    if not m:
        raise PlaybookError("the playbook page carries no data index (the page layout changed)")
    text = m.group(1).strip()
    return json.loads(text), text.encode("utf-8")


# ----------------------------------------------------------------------------------------------- checks
def shard_problems(family: str, st2: str, data, floor: int | None = None) -> list[str]:
    """Why a state file cannot be trusted, in words; empty when it can."""
    if not isinstance(data, dict) or not data:
        return ["the file is empty or not an object"]
    keys = [k for k in data if isinstance(k, str) and FIPS_RX.match(k)]
    if not keys:
        return ["the file holds no county"]
    out = []
    wrong = [k for k in keys if not k.startswith(st2)]
    if wrong:
        out.append("%d counties belong to another state (%s)" % (len(wrong), ", ".join(sorted(wrong)[:3])))
    bad = [k for k in keys if not isinstance(data[k], dict)]
    if bad:
        out.append("%d counties are not objects" % len(bad))
    if family == "capture":
        nov = [k for k in keys if isinstance(data[k], dict) and not isinstance(data[k].get("variants"), dict)]
        if len(nov) > len(keys) // 2:
            out.append("%d of %d counties carry no ladder" % (len(nov), len(keys)))
    if family == "ftm":
        norows = [k for k in keys if isinstance(data[k], dict) and not isinstance(data[k].get("rows"), list)]
        if len(norows) > len(keys) // 2:
            out.append("%d of %d counties carry no source rows" % (len(norows), len(keys)))
    if floor and len(keys) < floor * SHRINK_FLOOR:
        out.append("it lists %d counties where the saved copy has %d" % (len(keys), floor))
    return out


def index_problems(data, floor: int | None = None) -> list[str]:
    if not isinstance(data, dict):
        return ["the index is not an object"]
    out = []
    ci = data.get("county_index")
    need = max(INDEX_MIN_COUNTIES, int((floor or 0) * SHRINK_FLOOR))
    if not isinstance(ci, list) or len(ci) < need:
        out.append("the county list has %d counties, fewer than %d" % (len(ci) if isinstance(ci, list) else 0, need))
    if not isinstance(data.get("states"), dict) or len(data.get("states") or {}) < INDEX_MIN_STATES:
        out.append("the state table is missing")
    return out


# --------------------------------------------------------------------------------------- the saved copy
_MANIFEST: dict | None = None


def manifest(refresh: bool = False) -> dict:
    global _MANIFEST
    if _MANIFEST is None or refresh:
        p = baseline_dir() / "manifest.json"
        try:
            _MANIFEST = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _MANIFEST = {}
    return _MANIFEST


def _baseline_floor(name: str) -> int | None:
    entry = (manifest().get("files") or {}).get(name) or {}
    return entry.get("counties")


def _read_gz_json(p: Path):
    with gzip.open(p, "rb") as f:
        return json.loads(f.read().decode("utf-8"))


def baseline(family: str, st2: str):
    p = baseline_dir() / family / ("%s.json.gz" % _st2(st2))
    return _read_gz_json(p) if p.is_file() else None


def baseline_index():
    p = baseline_dir() / "index.json.gz"
    return _read_gz_json(p) if p.is_file() else None


# ------------------------------------------------------------------------------------------- the cache
def _cache_paths(family: str, key: str) -> tuple[Path, Path]:
    base = cache_dir() / family
    return base / ("%s.json" % key), base / ("%s.meta.json" % key)


def _cache_read(family: str, key: str):
    data_p, meta_p = _cache_paths(family, key)
    if not data_p.is_file():
        return None, None
    try:
        data = json.loads(data_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    try:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {"checked": datetime.fromtimestamp(data_p.stat().st_mtime, timezone.utc).isoformat()}
    return data, meta


def _cache_write(family: str, key: str, raw: bytes, meta: dict) -> None:
    data_p, meta_p = _cache_paths(family, key)
    _write_atomic(data_p, raw)
    _write_atomic(meta_p, json.dumps(meta, indent=1).encode("utf-8"))


def _touch_meta(family: str, key: str, meta: dict) -> None:
    _, meta_p = _cache_paths(family, key)
    meta = dict(meta, checked=_now_iso())
    _write_atomic(meta_p, json.dumps(meta, indent=1).encode("utf-8"))


def _age_hours(meta: dict | None) -> float:
    try:
        t = datetime.fromisoformat(str((meta or {}).get("checked")))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - t).total_seconds() / 3600.0
    except (TypeError, ValueError):
        return float("inf")


# ------------------------------------------------------------------------------------------- reading
_MEMO: dict = {}
SOURCES: dict = {}


def _resolve(family: str, key: str, url: str, parse, check, fetch=None, refresh: bool = False):
    """(data, where). parse(body) -> (data, raw bytes to cache); check(data) -> problems."""
    cached, meta = _cache_read(family, key)
    if cached is not None and not refresh and _age_hours(meta) < max_age_hours():
        return cached, {"from": "cache", "checked": (meta or {}).get("checked"), "url": url}
    notes = []
    if offline() and fetch is None:
        notes.append("offline: learn.datasift.ai was not asked")
    else:
        try:
            if fetch is not None:            # a test hook: read, check, never cache
                data, raw, headers = fetch(url), b"", {}
            else:
                status, body, headers = _http_get(url, etag=(meta or {}).get("etag") if cached is not None else None)
                if status == 304 and cached is not None:
                    _touch_meta(family, key, meta or {})
                    return cached, {"from": "live", "unchanged": True, "checked": _now_iso(), "url": url}
                data, raw = parse(body)
            probs = check(data)
            if probs:
                notes.append("the live file was refused: " + "; ".join(probs))
            else:
                if fetch is None:
                    _cache_write(family, key, raw, {"url": url, "checked": _now_iso(), "sha256": _sha(raw),
                                                    "etag": headers.get("etag"),
                                                    "last_modified": headers.get("last-modified")})
                return data, {"from": "live", "checked": _now_iso(), "url": url}
        except PlaybookError as e:
            notes.append(str(e))
        except Exception as e:  # noqa: BLE001  (any failure to read live falls back to a saved copy)
            notes.append("learn.datasift.ai did not answer (%s)" % _short(e))
    taken = str(manifest().get("taken") or "")
    checked = str((meta or {}).get("checked") or "")[:10]
    base = None
    if cached is None or (taken and checked and taken > checked):   # a saved copy newer than the cache wins
        base = baseline_index() if family == "index" else baseline(family, key)
    if cached is not None and base is None:
        return cached, {"from": "cache", "stale": True, "checked": (meta or {}).get("checked"), "url": url,
                        "note": "; ".join(notes)}
    if base is not None:
        return base, {"from": "baseline", "taken": manifest().get("taken"), "url": url, "note": "; ".join(notes)}
    raise PlaybookError("no copy of the %s for %s anywhere (%s)" % (
        "index" if family == "index" else family + " file", "the page" if family == "index" else "state " + key,
        "; ".join(notes) or "no saved copy"))


def shard(family: str, st2, *, fetch=None, refresh: bool = False) -> dict:
    """One state's file of one family: live, else the cache, else the copy in data/county_playbook."""
    if family not in FAMILIES:
        raise PlaybookError("unknown family %r (one of %s)" % (family, ", ".join(FAMILIES)))
    key = _st2(st2)
    memo = (family, key)
    if memo in _MEMO and not refresh:
        return _MEMO[memo]
    floor = _baseline_floor("%s/%s.json.gz" % (family, key))

    def parse(body: bytes):
        return json.loads(body.decode("utf-8")), body

    data, where = _resolve(family, key, FAMILY_URL[family] % key, parse,
                           lambda d: shard_problems(family, key, d, floor), fetch=fetch, refresh=refresh)
    _MEMO[memo], SOURCES[memo] = data, where
    return data


def index(*, fetch=None, refresh: bool = False) -> dict:
    """The page's own index (counties, state routing, record types). fetch, when given, returns the page HTML."""
    memo = ("index", "page")
    if memo in _MEMO and not refresh:
        return _MEMO[memo]
    floor = _baseline_floor("index.json.gz")

    def parse(body: bytes):
        return index_from_page(body.decode("utf-8", "replace"))

    page_fetch = None
    if fetch is not None:
        def page_fetch(url):
            return index_from_page(fetch(url))[0]
    data, where = _resolve("index", "page", PAGE_URL, parse, lambda d: index_problems(d, floor),
                           fetch=page_fetch, refresh=refresh)
    _MEMO[memo], SOURCES[memo] = data, where
    return data


def source(family: str, st2=None) -> dict:
    """Where the last read of a file came from: {"from": "live" | "cache" | "baseline", ...}."""
    if family == "index":
        return dict(SOURCES.get(("index", "page")) or {})
    return dict(SOURCES.get((family, _st2(st2))) or {})


def clear() -> None:
    """Forget what this process has read (tests, and a long-running process that wants a fresh look)."""
    _MEMO.clear()
    SOURCES.clear()
    global _MANIFEST
    _MANIFEST = None


def fetch_url(url: str):
    """A drop-in for a plain JSON fetch: a playbook file URL is served by shard(); any other URL is read live."""
    m = URL_RX.match(str(url))
    if m:
        return shard(m.group(1), m.group(2))
    status, body, _ = _http_get(str(url))
    return json.loads(body.decode("utf-8"))


def where_words(w: dict) -> str:
    """One line on where a read came from, for a person."""
    if not w:
        return "not read"
    if w.get("from") == "live":
        return "learn.datasift.ai, checked %s" % str(w.get("checked") or _today())[:10]
    if w.get("from") == "cache":
        s = "the local copy fetched %s" % str(w.get("checked") or "")[:10]
        return s + (" (learn.datasift.ai could not be read: %s)" % w["note"] if w.get("note") else "")
    if w.get("from") == "baseline":
        s = "the copy saved in SiftStack on %s" % (w.get("taken") or "an unknown date")
        return s + (" (%s)" % w["note"] if w.get("note") else "")
    return str(w)


# ------------------------------------------------------------------------------------ naming a county
STATE_ABBR = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
              "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
              "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana",
              "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
              "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri",
              "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
              "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio",
              "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island",
              "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
              "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin",
              "WY": "Wyoming"}
_SUFFIX_RX = re.compile(r"\b(county|parish)\b")


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii")
    s = s.lower().replace("&", " and ")
    s = re.sub(r"\bst\.?(?=\s)", "saint", s)
    s = re.sub(r"\bste\.?(?=\s)", "sainte", s)
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _state_of(token: str) -> str | None:
    t = _norm(token)
    if not t:
        return None
    if len(t) == 2 and t.upper() in STATE_ABBR:
        return t.upper()
    for ab, name in STATE_ABBR.items():
        if _norm(name) == t:
            return ab
    return None


def resolve(text, idx: dict | None = None) -> dict:
    """{"fips", "name", "st"} for "Knox, TN", "Knox County, Tennessee", "knox tn", "47093" or a city the
    page knows ("Columbus, OH"). Names shared by many states (Washington, Jefferson) need the state."""
    idx = idx if idx is not None else index()
    ci = idx.get("county_index") or []
    by_fips = {e[0]: e for e in ci if isinstance(e, (list, tuple)) and len(e) >= 3}
    raw = str(text or "").strip()
    if not raw:
        raise PlaybookError("name a county, for example \"Knox, TN\" or its FIPS code 47093")
    digits = raw.replace(" ", "")
    if digits.isdigit() and len(digits) in (4, 5):
        e = by_fips.get(digits.zfill(5))
        if not e:
            raise PlaybookError("no county with FIPS code %s" % digits.zfill(5))
        return {"fips": e[0], "name": e[1], "st": e[2]}
    st = None
    name = raw
    if "," in raw:
        head, tail = raw.rsplit(",", 1)
        st = _state_of(tail)
        if st:
            name = head
    if st is None:
        parts = raw.split()
        for n in (3, 2, 1):  # a trailing state: "knox tn", "kanawha west virginia"
            if len(parts) > n:
                cand = _state_of(" ".join(parts[-n:]))
                if cand:
                    st, name = cand, " ".join(parts[:-n])
                    break
    want = _norm(name)
    want_bare = _SUFFIX_RX.sub(" ", want).strip()
    want_bare = re.sub(r"\s+", " ", want_bare)

    def matches(e) -> bool:
        if st and e[2] != st:
            return False
        n = _norm(e[1])
        return n == want or n == want_bare or _SUFFIX_RX.sub(" ", n).strip() == want_bare

    hits = [e for e in ci if matches(e)]
    if not hits:
        city = (idx.get("city_aliases") or {}).get(want_bare)
        e = by_fips.get(city) if city else None
        if e and (not st or e[2] == st):
            return {"fips": e[0], "name": e[1], "st": e[2]}
        raise PlaybookError("no county named %r%s" % (name.strip(), " in " + STATE_ABBR.get(st, st) if st else ""))
    if len(hits) > 1:
        raise PlaybookError("%d counties are named %s: add the state (%s)" % (
            len(hits), hits[0][1], ", ".join("%s %s" % (e[1], e[2]) for e in sorted(hits, key=lambda e: e[2])[:12])))
    e = hits[0]
    return {"fips": e[0], "name": e[1], "st": e[2]}


# ------------------------------------------------------------------------------------- one county's view
def record_type(label: str) -> str:
    t = str(label or "").lower()
    for kind, words in TYPE_RULES:
        if any(w in t for w in words):
            return kind
    return "other"


def county(text, *, fetch=None, page_fetch=None) -> dict:
    """Everything the playbook holds for one county, from all three families and the index. fetch reads a
    state file by URL and page_fetch the page's HTML (both for tests); by default the usual order applies."""
    idx = index(fetch=page_fetch)
    c = resolve(text, idx)
    fips, st2 = c["fips"], c["fips"][:2]
    cty = (shard("county", st2, fetch=fetch).get(fips) or {})
    cap = (shard("capture", st2, fetch=fetch).get(fips) or {})
    ftm = (shard("ftm", st2, fetch=fetch).get(fips) or {})
    st_entry = (idx.get("states") or {}).get(c["st"]) or {}
    meta = idx.get("meta") or {}
    return {"fips": fips, "name": c["name"], "st": c["st"], "state_name": st_entry.get("name") or STATE_ABBR.get(c["st"], c["st"]),
            "state": st_entry, "routing": st_entry.get("ftm") or {}, "county": cty, "capture": cap,
            "ftm_rows": list(ftm.get("rows") or []), "ftm_types": list(meta.get("ftm_types") or []),
            "obituary": meta.get("obituary") or {},
            "sources": {"index": source("index"), "county": source("county", st2), "capture": source("capture", st2),
                        "ftm": source("ftm", st2)}}


def slug(view: dict) -> str:
    name = re.sub(r"[^A-Za-z0-9]+", "-", str(view["name"])).strip("-")
    return "%s-%s-%s" % (view["fips"], name, view["st"])


def _guarded_window(view: dict) -> str | None:
    """county-data's honest window (shard_guard drops a month that reads zero because deeds land late)."""
    try:
        if str(SRC) not in sys.path:
            sys.path.insert(0, str(SRC))
        import shard_guard
        st_shard = _MEMO.get(("county", view["fips"][:2])) or {}
        g = shard_guard.county_from(st_shard, view["fips"]) if view["fips"] in st_shard else None
        return (g or {}).get("window_used")
    except Exception:  # noqa: BLE001  (the guard is a note on the summary, never a reason to fail it)
        return None


def ladder(view: dict) -> tuple[str, list, list]:
    """(default variant, default rungs, other rungs): the page shows the AI ladder only when an AI rung won."""
    cap = view.get("capture") or {}
    variants = cap.get("variants") or {}
    lists = list(variants.get("lists") or [])
    ai = list(variants.get("ai") or [])
    ai_ok = bool(cap.get("ai_provisioned")) and any(r.get("ai") is not None for r in ai)
    if ai_ok:
        return "ai", ai, lists
    return "lists", lists, []


def _rung_kind(r: dict) -> str:
    if r.get("ai") is not None:
        return "AI score"
    return "Stack" if len(r.get("keys") or []) > 1 else "List"


def _rung_notes(r: dict, non_disclosure: bool) -> str:
    out = []
    if r.get("thin"):
        out.append("small sample: %s recent deals, verify as you work it" % _int(r.get("marg_deals")))
    if r.get("est"):
        out.append("large list: this rung is priced from a same-day sample")
    g = r.get("median_gross")
    if g is not None and not non_disclosure:
        try:
            if float(g) < 0:
                out.append("negative typical gross: buys here run at or above model value, so verify your spread")
        except (TypeError, ValueError):
            pass
    return "; ".join(out)


def _ladder_table(rungs: list, cap: dict, non_disclosure: bool) -> list[str]:
    deals, supply = cap.get("deals"), cap.get("base_supply")
    bdpd = round(supply / deals, 1) if deals and supply else None
    lines = ["| Rung | List to pull | Kind | Plan | Doors per deal (this rung) | Vs baseline | New deals reached | "
             "Typical gross | Market share after | List size | Total live doors | Notes |",
             "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
             "|  | County baseline: every single-family home |  |  | %s | 1x | %s | %s | 100%% | %s | %s |  |" % (
                 _num(bdpd), _int(deals), "not public" if non_disclosure else _money(cap.get("baseline_gross")),
                 _int(supply), _int(supply))]
    last_p = None
    for i, r in enumerate(rungs, 1):
        p = r.get("priority")
        if p != last_p:
            lines.append("|  | **Priority %s: %s** |  |  |  |  |  |  |  |  |  |  |" % (p, LADDER_TIERS.get(p, "")))
            last_p = p
        dpd = r.get("marg_dpd")
        lift = (round(bdpd / dpd, 1) if bdpd and dpd else None)
        lift_txt = "n/a" if lift is None else ("<0.1x" if lift < 0.1 else "%sx" % _num(lift))
        lines.append("| %d | %s | %s | %s | %s | %s | %s | %s | %s%% | %s | %s | %s |" % (
            i, _cell(r.get("label")), _rung_kind(r), _cell(r.get("plan")), _num(dpd), lift_txt,
            _int(r.get("marg_deals")), "not public" if non_disclosure else _money(r.get("median_gross")),
            _num(r.get("cum_share")), _int(r.get("list_size")), _int(r.get("cum_supply")),
            _cell(_rung_notes(r, non_disclosure))))
    return lines


def provider_gaps(view: dict) -> list[dict]:
    """Record types SiftMap's provider data does not carry (or barely carries) in the county."""
    out = []
    for e in (view.get("county") or {}).get("ftm") or []:
        if e.get("v") in GAP_VALUES:
            out.append({"k": e.get("k"), "v": e.get("v"), "why": GAP_VALUES[e.get("v")], "src": e.get("src")})
    return out


def routing_words(view: dict) -> list[str]:
    r = view.get("routing") or {}
    out = []
    if r.get("process") == "judicial":
        out.append("Foreclosure here is judicial: the first public signal is the court filing (lis pendens or "
                   "complaint), and cases run long, so a lead stays workable for months.")
    elif r.get("process"):
        out.append("Foreclosure here is nonjudicial: notices move to auction in roughly 60 to 180 days, so "
                   "speed to contact decides who gets the deal.")
    if r.get("either"):
        out.append("Lenders here can take either path, so check both the recorder and the court docket.")
    if r.get("tax"):
        out.append("Tax sales are %s%s." % (r["tax"], " (%s)" % r["tax_note"] if r.get("tax_note") else ""))
    if r.get("statute"):
        st = r["statute"]
        out.append("Public records: %s." % (", ".join(st) if isinstance(st, list) else st))
    if r.get("aggregator"):
        out.append("Statewide notice feed: %s." % r["aggregator"])
    return out


def _ftm_counts(rows: list) -> dict:
    v = sum(1 for r in rows if r.get("v"))
    return {"rows": len(rows), "verified": v, "verify_locally": len(rows) - v,
            "no_url": sum(1 for r in rows if not r.get("u"))}


def summary_md(view: dict) -> str:
    """The page's visible cards for the county, in words: one file a person can read and Claude can work from."""
    cap, cty = view.get("capture") or {}, view.get("county") or {}
    nd = bool((view.get("state") or {}).get("non_disclosure"))
    title = "%s County, %s" % (view["name"], view["st"])
    L = ["# %s: Doors per Deal and first-to-market sources" % title, ""]
    src = view.get("sources") or {}
    L.append("Saved %s from the County List Playbook (%s). The ladder came from %s; the source list from %s." % (
        _today(), PAGE_URL + "#" + view["fips"], where_words(src.get("capture")), where_words(src.get("ftm"))))
    L.append("")

    # Overview
    deals, supply = cap.get("deals"), cap.get("base_supply")
    L += ["## Overview", ""]
    if deals:
        L.append("- **%s investor deals** in %s, against **%s single-family homes**: one deal for every **%s doors** "
                 "county wide." % (_int(deals), cap.get("window") or "the window", _int(supply),
                                   _num(supply / deals if supply else None)))
        if not nd and cap.get("baseline_gross") is not None:
            L.append("- Typical gross spread on those deals: **%s**." % _money(cap.get("baseline_gross")))
        if cap.get("built"):
            L.append("- The ladder was measured %s." % cap["built"])
    elif supply:
        L.append("- No investor deals were measured here in %s, across **%s single-family homes**." % (
            cap.get("window") or "the window", _int(supply)))
    if not ladder(view)[1]:
        L.append("- The playbook has no measured ladder for this county (too few recent investor deals to rank "
                 "the lists); work from the first-to-market sources below and the state's routing.")
    if nd:
        L.append("- %s is a non-disclosure state: sale prices are not public, so spreads read \"not public\"." %
                 view.get("state_name"))
    for line in routing_words(view):
        L.append("- " + line)
    L.append("")

    # Work order
    variant, rungs, other = ladder(view)
    if rungs:
        L += ["## Work order: the lists to pull, in order", "",
              "Each rung counts only the deals the rungs above it did not already reach, so its doors per deal "
              "prices the NEXT pull, not the list on its own. Market share after is the running share of the "
              "county's investor deals your pulls reach so far.", ""]
        if variant == "ai":
            L += ["### With the AI score (the page's default view here; AI rungs need the county's off-market AI "
                  "add-on)", ""]
        L += _ladder_table(rungs, cap, nd)
        L.append("")
        if other:
            L += ["### All lists, without the AI add-on", ""]
            L += _ladder_table(other, cap, nd)
            L.append("")

    # Obituary
    ob = view.get("obituary") or {}
    n = cty.get("obit_supply") or 0
    if ob.get("total"):
        months = ob.get("months") or 0
        pm = max(1, round(n / months)) if n and months else 0
        inf = ob.get("inferred_dpd") or {}
        L += ["## Obituary: the earliest deceased-owner signal", ""]
        if n:
            L.append("- **%s homes** here are flagged by an owner's obituary since %s, about **%s a month**. No "
                     "probate case exists yet and no provider list has them." % (_int(n), ob.get("since") or "December 2025", _int(pm)))
        else:
            L.append("- None recorded in this county yet; nationwide it is %s homes and growing." % _int(ob.get("total")))
        if inf:
            L.append("- The funnel math puts obituary at %s to %s doors per deal (call it %s), while the county's "
                     "own sold history fills in." % (inf.get("optimistic"), inf.get("conservative"), inf.get("base")))
        L.append("- Contact the family gently, never the person who died. The estates and heirs chain works these.")
        L.append("")

    # First to market
    rows = view.get("ftm_rows") or []
    counts = _ftm_counts(rows)
    L += ["## First to market: where the county's own records live", ""]
    L.append("Pulled straight from the county the day it hits public record, 30 to 90 days before it shows up "
             "in anyone's paid data. %s sources researched here: %s confirmed on a live page, %s to verify "
             "locally (researched but not confirmed, often a login or app-based portal). `ftm_research.md` is "
             "the list to confirm them by." % (counts["rows"], counts["verified"], counts["verify_locally"]))
    L.append("")
    gaps = provider_gaps(view)
    if gaps:
        proven = [g for g in gaps if g["k"] in PROVEN]
        if proven:
            L.append("**Provider data is missing or thin here for:** %s. These are proven deal makers and nobody "
                     "sells them in this county, so the county pulls below are the only way in." % ", ".join(
                         TYPE_LABEL.get(g["k"], g["k"]) for g in proven))
            L.append("")
    for p in ("A", "B", "C", "N"):
        group = [r for r in rows if (r.get("p") or "C") == p]
        if not group:
            continue
        L.append("### Priority %s: %s" % (p, PRIORITY_WORDS.get(p, "")))
        L.append("")
        for r in group:
            flag = "verified" if r.get("v") else "verify locally"
            L.append("- **%s** (%s). %s" % (_cell(r.get("t")), flag, _cell(r.get("o"))))
            bits = []
            if r.get("u"):
                bits.append("Source: %s" % r["u"])
            if r.get("ph"):
                bits.append("Phone: %s" % _cell(r["ph"]))
            if r.get("a"):
                bits.append("Office: %s" % _cell(r["a"]))
            if r.get("foia"):
                bits.append("Records: %s" % _cell(r["foia"]))
            if r.get("d"):
                bits.append("Access: %s" % _cell(r["d"]))
            if r.get("c"):
                bits.append("Updates: %s" % _cell(r["c"]))
            if bits:
                L.append("  " + ". ".join(bits) + ".")
            if r.get("n"):
                L.append("  " + _cell(r["n"]))
        L.append("")

    # Top ZIPs
    zips = list(cty.get("zips") or [])
    window = _guarded_window(view)
    if zips:
        L += ["## Top ZIPs", ""]
        if window:
            L.append("From the county list file, window %s." % window)
            L.append("")
        L.append("| ZIP | Stars | Investor deals | Doors | Doors per deal | Typical gross | Momentum | What stands out |")
        L.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
        for z in sorted(zips, key=lambda z: (-(z.get("stars") or 0), -(z.get("deals") or 0)))[:25]:
            sig = ", ".join("%s %s%%" % (s.get("label"), _num(100 * (s.get("share") or 0), 0)) for s in (z.get("signals") or [])[:3])
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                z.get("zip"), z.get("stars", ""), _int(z.get("deals")), _int(z.get("list_size")), _num(z.get("dpd")),
                "not public" if nd else _money(z.get("median_gross")), _num(z.get("momentum"), 2), _cell(sig)))
        L.append("")

    # Price bands
    bands = list(cty.get("price_bands") or [])
    if bands:
        L += ["## Price bands", "", "| Band | Investor deals | Doors | Doors per deal |", "| --- | ---: | ---: | ---: |"]
        for b in bands:
            L.append("| %s | %s | %s | %s |" % (_cell(b.get("band")), _int(b.get("deals")), _int(b.get("list_size")),
                                               _num(b.get("dpd"))))
        L.append("")

    L += ["## Where these numbers came from", "",
          "- The ladder: %s." % where_words(src.get("capture")),
          "- ZIPs, price bands, obituary supply, provider coverage: %s." % where_words(src.get("county")),
          "- First-to-market sources: %s." % where_words(src.get("ftm")),
          "- County names and state routing: %s." % where_words(src.get("index")),
          "- The saved copy is refreshed with `python src/county_playbook.py refresh --baseline`; any read prefers "
          "the live page and falls back to it."]
    return "\n".join(L).rstrip() + "\n"


def source_rows(view: dict) -> list[dict]:
    """The first-to-market source sheet: the first-to-market chain's step 1 columns plus research columns."""
    out = []
    for r in view.get("ftm_rows") or []:
        out.append({
            "record_type": record_type(r.get("t")),
            "priority": r.get("p") or "",
            "data_type": r.get("t") or "",
            "office": r.get("o") or "",
            "url": r.get("u") or "",
            "phone": r.get("ph") or "",
            "office_address": r.get("a") or "",
            "records_request": r.get("foia") or "",
            "access": r.get("d") or "",
            "cadence": r.get("c") or "",
            "cost": "",
            "intake_path": "",
            "verified": "yes" if r.get("v") else "verify locally",
            "link_check": "",
            "last_checked": "",
            "research_status": "spot-check" if r.get("v") else "to confirm",
            "research_notes": "",
            "notes": r.get("n") or "",
        })
    order = {"A": 0, "B": 1, "C": 2, "N": 3}
    out.sort(key=lambda x: (order.get(x["priority"], 4), 0 if x["verified"] != "yes" else 1))
    return out


def research_md(view: dict, rows: list[dict] | None = None) -> str:
    """The onboarding's research list: where each record type lives here, and what to confirm, in order."""
    rows = rows if rows is not None else source_rows(view)
    title = "%s County, %s" % (view["name"], view["st"])
    counts = _ftm_counts(view.get("ftm_rows") or [])
    L = ["# %s: where the first-to-market data lives, and what to confirm" % title, ""]
    L.append("The County List Playbook researched %d sources for %s: %d were confirmed on a live page and %d are "
             "marked verify locally. This list turns that into sources you can pull from. Work it top to bottom "
             "and write what you find in `ftm_sources.csv` (columns research_status, intake_path, cost, "
             "last_checked, research_notes). The first-to-market chain's step 1 starts from that sheet." % (
                 counts["rows"], title, counts["verified"], counts["verify_locally"]))
    L.append("")
    L += ["## How each record type reaches the public here", ""]
    for line in routing_words(view) or ["The state's routing is not in the playbook; confirm it with the county."]:
        L.append("- " + line)
    L.append("")
    gaps = provider_gaps(view)
    if gaps:
        L += ["## Not in provider data here: the county is the only way in", ""]
        for g in gaps:
            L.append("- **%s**: %s.%s" % (TYPE_LABEL.get(g["k"], g["k"]), g["why"],
                                           " Where it comes from: %s." % g["src"] if g.get("src") else ""))
        L.append("")

    def item(r: dict) -> str:
        where = r["url"] or (("records request: " + r["records_request"]) if r["records_request"] else "no link found yet")
        return "- [ ] **%s** (%s): %s. %s" % (_cell(r["data_type"]), TYPE_LABEL.get(r["record_type"], r["record_type"]),
                                             _cell(r["office"]).rstrip("."), where)

    confirm = [r for r in rows if r["verified"] != "yes" and r["url"] and r["priority"] in ("A", "B")]
    nolink = [r for r in rows if not r["url"] and r["priority"] in ("A", "B")]
    spot = [r for r in rows if r["verified"] == "yes" and r["priority"] == "A"]
    later = [r for r in rows if r["priority"] not in ("A", "B")]

    L += ["## 1. Confirm these first (Priority A and B, marked verify locally, with a link)", ""]
    if confirm:
        L.append("For each one: open the link; find how a NEW record shows up (a search by filing date, a published "
                 "list, an export, an email alert, or only a records request); what each record carries (address, "
                 "parcel, owner, filing date); whether it needs a login, a subscription or a fee; and how often it "
                 "changes. Compare the newest record's date with today: a portal can keep serving an old file.")
        L.append("")
        L += [item(r) for r in confirm]
    else:
        L.append("Nothing: every Priority A and B source here with a link was confirmed on a live page.")
    L.append("")
    if nolink:
        L += ["## 2. Find a way in where no link was found", "",
              "Search the office's own site and the state's court or recorder portal; if nothing is online, send "
              "the records request (the statute and response time are above) and note the date sent.", ""]
        L += [item(r) for r in nolink]
        L.append("")
    L += ["## %d. Spot-check the confirmed Priority A sources" % (3 if nolink else 2), "",
          "Links move. Open each once, read the newest record, and fill in how to pull it.", ""]
    L += [item(r) for r in spot] or ["- None marked confirmed here."]
    L.append("")
    have = {r["record_type"] for r in rows}
    missing = [k for k in CANONICAL_TYPES if k not in have]
    n = 4 if nolink else 3
    if missing:
        L += ["## %d. Record types with no source found yet" % n, "",
              "Research where each lives in this county (the `first-market-county-data` skill's office guide and "
              "research prompts), then add a row to the sheet.", ""]
        for k in missing:
            t = next((x for x in view.get("ftm_types") or [] if x.get("k") == k), {})
            L.append("- [ ] **%s**%s" % (TYPE_LABEL.get(k, k), ": %s" % t["win"] if t.get("win") else ""))
        L.append("")
        n += 1
    if later:
        L += ["## %d. Priority C, once the first sources are coming in" % n, ""]
        L += [item(r) for r in later]
        L.append("")
    L += ["## When a source is confirmed", "",
          "- Set `research_status` to confirmed, write the `intake_path` the first-to-market chain's step 2 uses "
          "(notice_site, photos, pdf, csv, records_request) and the `cost`.",
          "- A source that is gone: research_status dead, with what replaced it in research_notes.",
          "- `python src/county_playbook.py check --county \"%s, %s\"` opens every link once and fills link_check "
          "and last_checked; a link that answers is not yet a confirmed source." % (view["name"], view["st"]),
          "- Nothing here contacts a homeowner or spends money. A records request goes to a county office."]
    return "\n".join(L).rstrip() + "\n"


def _write_csv(path: Path, rows: list[dict]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=SOURCE_COLUMNS, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in SOURCE_COLUMNS})
    _write_atomic(path, buf.getvalue().encode("utf-8"))


def _read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def save(text, out: Path | None = None, *, fetch=None, keep_research: bool = True) -> dict:
    """The onboarding save for one county. A sheet already worked keeps its research columns."""
    view = county(text, fetch=fetch)
    folder = Path(out or out_dir()) / slug(view)
    folder.mkdir(parents=True, exist_ok=True)
    raw = {"fips": view["fips"], "county": view["name"], "state": view["st"], "state_name": view["state_name"],
           "saved_on": _today(), "page": PAGE_URL + "#" + view["fips"], "sources": view["sources"],
           "state_routing": view["routing"], "state_entry": view["state"], "county_data": view["county"],
           "ladder": view["capture"], "ftm_sources": view["ftm_rows"], "ftm_types": view["ftm_types"],
           "obituary_national": view["obituary"]}
    _write_atomic(folder / "playbook.json", json.dumps(raw, indent=1, ensure_ascii=False).encode("utf-8"))
    _write_atomic(folder / "playbook.md", summary_md(view).encode("utf-8"))
    rows = source_rows(view)
    sheet = folder / "ftm_sources.csv"
    kept = 0
    if keep_research and sheet.is_file():
        old = {(r.get("data_type"), r.get("office"), r.get("url")): r for r in _read_csv(sheet)}
        for r in rows:
            prev = old.get((r["data_type"], r["office"], r["url"]))
            if not prev:
                continue
            worked = False
            for k in ("cost", "intake_path", "link_check", "last_checked", "research_status", "research_notes"):
                if prev.get(k) and prev[k] != r[k]:
                    r[k] = prev[k]
                    worked = True
            kept += worked
    _write_csv(sheet, rows)
    _write_atomic(folder / "ftm_research.md", research_md(view, rows).encode("utf-8"))
    counts = _ftm_counts(view.get("ftm_rows") or [])
    return {"folder": str(folder), "fips": view["fips"], "name": view["name"], "st": view["st"],
            "rungs": len(ladder(view)[1]), "sources": counts, "kept_research": kept, "from": view["sources"]}


# ----------------------------------------------------------------------------------- the link check
def link_verdict(status: int | None, final_url: str, start_url: str, body: bytes, error: str = "") -> str:
    """One short line on what a source link did when opened once."""
    if error:
        return "did not answer (%s)" % error[:80]
    if status in (401, 403, 429):
        return "refused (HTTP %s): open it in a browser" % status
    if status in (404, 410):
        return "not found (HTTP %s)" % status
    if status is None or status >= 400:
        return "error (HTTP %s)" % status
    text = body[:200000].decode("utf-8", "replace").lower()
    note = ""
    try:
        a, b = urllib.parse.urlsplit(start_url), urllib.parse.urlsplit(final_url)
        if final_url and a.netloc.lower().removeprefix("www.") != b.netloc.lower().removeprefix("www."):
            note = ", moved to %s" % b.netloc
    except ValueError:
        pass
    if any(w in text for w in LOGIN_WORDS):
        return "answers (HTTP %s%s), behind a login or a check page" % (status, note)
    return "answers (HTTP %s%s)" % (status, note)


def _verdict_kind(verdict: str) -> str:
    if "behind a login" in verdict:
        return "behind a login"
    return verdict.split(" (")[0].split(",")[0]


def _open_once(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                                             "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
                                              "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return link_verdict(r.status, r.geturl(), url, r.read(200000))
    except urllib.error.HTTPError as e:
        return link_verdict(e.code, url, url, b"")
    except Exception as e:  # noqa: BLE001  (a dead link is a finding, not a failure)
        return link_verdict(None, url, url, b"", _short(e))


def check(text, out: Path | None = None, *, opener=None, workers: int = 6) -> dict:
    """Open every source link in the county's sheet once and write what answered. Saves the county first
    when it has not been saved. Never marks a source confirmed: a link that answers is only a start."""
    view = county(text)
    folder = Path(out or out_dir()) / slug(view)
    sheet = folder / "ftm_sources.csv"
    if not sheet.is_file():
        save(text, out)
    rows = _read_csv(sheet)
    urls = sorted({r["url"] for r in rows if r.get("url")})
    open_one = opener or _open_once
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(urls) or 1))) as ex:
        verdicts = dict(zip(urls, ex.map(open_one, urls)))
    today = _today()
    for r in rows:
        if r.get("url"):
            r["link_check"] = verdicts.get(r["url"], "")
            r["last_checked"] = today
    tally = Counter(_verdict_kind(v) for v in verdicts.values())
    _write_csv(sheet, rows)
    _write_atomic(folder / "ftm_research.md", research_md(view, [dict(x) for x in rows]).encode("utf-8"))
    return {"folder": str(folder), "links": len(urls), "sources": sum(1 for r in rows if r.get("url")),
            "tally": dict(tally), "verdicts": verdicts}


# ------------------------------------------------------------------------------------------ refreshing
def states(idx: dict | None = None) -> list[str]:
    idx = idx if idx is not None else index()
    found = {str(e[0])[:2] for e in idx.get("county_index") or [] if isinstance(e, (list, tuple)) and e}
    found |= {str(f)[:2] for f in idx.get("shard_index") or []}
    return sorted(x for x in found if x.isdigit() and len(x) == 2)


def refresh(st_list=None, out=print) -> dict:
    """Pull the live files into the local cache (not the saved copy). Returns counts by where each came from."""
    tally = Counter()
    idx = index(refresh=True)
    tally["index:" + source("index").get("from", "?")] += 1
    for st2 in (st_list or states(idx)):
        for fam in FAMILIES:
            shard(fam, st2, refresh=True)
            w = source(fam, st2)
            tally["%s:%s" % (fam, w.get("from"))] += 1
            if w.get("from") != "live":
                out("%s %s: %s" % (fam, st2, where_words(w)))
    return dict(tally)


def refresh_baseline(st_list=None, *, force: bool = False, fetch_bytes=None, taken: str | None = None,
                     out=print) -> dict:
    """Maintainers: rewrite data/county_playbook from the live site. A state file that lost counties against
    the saved copy is refused unless force. The gzip is deterministic, so an unchanged file is the same bytes."""
    get = fetch_bytes or (lambda url: _http_get(url)[1])
    base = baseline_dir()
    old = manifest(refresh=True)
    files = dict(old.get("files") or {})
    changed, refused, kept_old = [], [], set()
    page = get(PAGE_URL)
    idx, idx_raw = index_from_page(page.decode("utf-8", "replace"))
    probs = index_problems(idx, _baseline_floor("index.json.gz"))
    if probs and not force:
        raise PlaybookError("the live index was refused: " + "; ".join(probs))
    todo = list(st_list or states(idx))
    blobs = {"index.json.gz": (idx_raw, len(idx.get("county_index") or []))}
    ftm_rows = ftm_verified = 0
    windows, built = Counter(), Counter()
    for st2 in todo:
        for fam in FAMILIES:
            name = "%s/%s.json.gz" % (fam, st2)
            raw = get(FAMILY_URL[fam] % st2)
            data = json.loads(raw.decode("utf-8"))
            p = shard_problems(fam, st2, data, (files.get(name) or {}).get("counties"))
            if p and not force:
                refused.append("%s: %s" % (name, "; ".join(p)))
                kept_old.add(name)
                continue
            n = sum(1 for k in data if FIPS_RX.match(str(k)))
            blobs[name] = (raw, n)
            for v in data.values():
                if not isinstance(v, dict):
                    continue
                if fam == "ftm":
                    rows = v.get("rows") or []
                    ftm_rows += len(rows)
                    ftm_verified += sum(1 for r in rows if r.get("v"))
                elif fam == "county" and v.get("window"):
                    windows[v["window"]] += 1
                elif fam == "capture" and v.get("built"):
                    built[v["built"]] += 1
    for name, (raw, n) in blobs.items():
        gz = _gz(raw)
        target = base / name
        if not target.is_file() or target.read_bytes() != gz:
            _write_atomic(target, gz)
            changed.append(name)
        files[name] = {"sha256": _sha(raw), "bytes": len(raw), "gz_bytes": len(gz), "counties": n}
    full = not st_list
    if full:
        keep = set(blobs) | kept_old          # a refused file keeps its old copy and its old entry
        files = {k: v for k, v in files.items() if k in keep}
    totals = old.get("totals") or {}
    if full:
        totals = {"counties": len(idx.get("county_index") or []), "states": len(todo),
                  "ftm_rows": ftm_rows, "ftm_verified": ftm_verified, "ftm_verify_locally": ftm_rows - ftm_verified,
                  "county_window": windows.most_common(1)[0][0] if windows else None,
                  "ladder_built": "%s .. %s" % (min(built), max(built)) if built else None}
    m = {"what": "The County List Playbook's whole data set, every county and every family, as served by "
                 "learn.datasift.ai. Read through src/county_playbook.py.",
         "page": PAGE_URL, "taken": taken or _today(), "families": {f: {"url": FAMILY_URL[f] % "<st>", "about": FAMILY_ABOUT[f]}
                                                                for f in FAMILIES},
         "totals": totals,
         "caveats": [
             "The county list file (county/) reads its newest month as zero in every county that carries a monthly "
             "trend: deeds reach the data four to eight weeks after a closing. shard_guard.py drops that month at "
             "read time; the published figures are kept as published.",
             "The first-to-market sources marked verify locally were researched but not confirmed on a live page "
             "(often a login or app-based county portal). The onboarding save turns them into a research list.",
             "The site's Last-Modified header is its deploy time, not the data's build date; the ladder carries its "
             "own build date per county (built) and each file its measured window.",
         ],
         "files": dict(sorted(files.items()))}
    if refused and not force:
        m["refused_last_refresh"] = refused
    _write_atomic(base / "manifest.json", (json.dumps(m, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
    manifest(refresh=True)
    for r in refused:
        out("refused " + r)
    return {"changed": changed, "refused": refused, "files": len(files), "totals": totals}


def verify() -> list[str]:
    """Problems with the saved copy: a file missing, a hash that does not match, a county missing from a family."""
    m = manifest(refresh=True)
    if not m:
        return ["no manifest in %s" % baseline_dir()]
    probs = []
    files = m.get("files") or {}
    idx = None
    for name, entry in sorted(files.items()):
        p = baseline_dir() / name
        if not p.is_file():
            probs.append("%s is missing" % name)
            continue
        with gzip.open(p, "rb") as f:
            raw = f.read()
        if _sha(raw) != entry.get("sha256"):
            probs.append("%s does not match its hash" % name)
        if name == "index.json.gz":
            idx = json.loads(raw.decode("utf-8"))
    if idx is None:
        return probs + ["the index is missing"]
    want = {e[0] for e in idx.get("county_index") or []}
    for fam in FAMILIES:
        have = set()
        for st2 in states(idx):
            name = "%s/%s.json.gz" % (fam, st2)
            if name not in files:
                probs.append("%s is not in the manifest" % name)
                continue
            p = baseline_dir() / name
            if p.is_file():
                have |= {k for k in _read_gz_json(p) if FIPS_RX.match(str(k))}
        lost = want - have
        if lost:
            probs.append("%s: %d counties missing (%s)" % (fam, len(lost), ", ".join(sorted(lost)[:5])))
    return probs


def status_lines() -> list[str]:
    m = manifest(refresh=True)
    t = m.get("totals") or {}
    out = []
    if m:
        size = sum((e.get("gz_bytes") or 0) for e in (m.get("files") or {}).values())
        out.append("Saved copy: data/county_playbook, taken %s, %s files, %.1f MB." % (
            m.get("taken"), len(m.get("files") or {}), size / 1e6))
        if t:
            out.append("  %s counties in %s states; %s first-to-market sources (%s verified, %s verify locally)." % (
                _int(t.get("counties")), t.get("states"), _int(t.get("ftm_rows")), _int(t.get("ftm_verified")),
                _int(t.get("ftm_verify_locally"))))
            out.append("  Ladder measured %s; county list window %s." % (t.get("ladder_built"), t.get("county_window")))
    else:
        out.append("No saved copy in %s." % baseline_dir())
    cached = Counter()
    newest = ""
    for fam in FAMILIES + ("index",):
        d = cache_dir() / fam
        if d.is_dir():
            for meta_p in d.glob("*.meta.json"):
                cached[fam] += 1
                try:
                    newest = max(newest, json.loads(meta_p.read_text(encoding="utf-8")).get("checked") or "")
                except (OSError, ValueError):
                    pass
    if cached:
        out.append("Local cache (%s): %s; newest check %s." % (
            cache_dir(), ", ".join("%s %d" % (k, v) for k, v in sorted(cached.items())), newest[:16] or "unknown"))
    else:
        out.append("Local cache (%s): empty. Reads go to learn.datasift.ai, then the saved copy." % cache_dir())
    out.append("Live reads: %s (cache freshness %s hours)." % ("off" if offline() else "on", _num(max_age_hours())))
    return out


# ------------------------------------------------------------------------------------------------- CLI
def _say(s: str) -> None:
    try:
        print(s)
    except UnicodeEncodeError:
        print(s.encode("ascii", "replace").decode("ascii"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The County List Playbook, saved in SiftStack: Doors per Deal and "
                                             "first-to-market sources for every U.S. county.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="what is saved, and how old")
    p_show = sub.add_parser("show", help="print a county's playbook")
    p_show.add_argument("--county", required=True, help='"Knox, TN", "Knox County, Tennessee" or a FIPS code')
    p_save = sub.add_parser("save", help="the onboarding save: four files a county")
    p_save.add_argument("--county", action="append", required=True, help="repeat for each county you work")
    p_save.add_argument("--out", help="folder to save into (default output/county_playbook)")
    p_save.add_argument("--check-links", action="store_true", help="also open every source link once")
    p_check = sub.add_parser("check", help="open each source link once and write what answered")
    p_check.add_argument("--county", action="append", required=True)
    p_check.add_argument("--out")
    p_ref = sub.add_parser("refresh", help="pull the live files into the local cache")
    p_ref.add_argument("--state", action="append", help="two-digit state FIPS (repeat); default every state")
    p_ref.add_argument("--baseline", action="store_true", help="maintainers: rewrite data/county_playbook")
    p_ref.add_argument("--force", action="store_true", help="with --baseline: keep a file that lost counties")
    sub.add_parser("verify", help="check the saved copy against its hashes and coverage")
    a = ap.parse_args(argv)

    try:
        if a.cmd == "status":
            for line in status_lines():
                _say(line)
            return 0
        if a.cmd == "verify":
            probs = verify()
            if probs:
                for p in probs:
                    _say("PROBLEM " + p)
                return 1
            t = manifest().get("totals") or {}
            _say("ok: %s files, every one matches its hash; %s counties present in all three families." % (
                len(manifest().get("files") or {}), _int(t.get("counties"))))
            return 0
        if a.cmd == "show":
            _say(summary_md(county(a.county)))
            return 0
        if a.cmd == "save":
            for c in a.county:
                r = save(c, Path(a.out) if a.out else None)
                s = r["sources"]
                _say("%s County, %s (%s): saved to %s" % (r["name"], r["st"], r["fips"], r["folder"]))
                _say("  %d rungs on the work order; %d first-to-market sources, %d verified, %d to verify locally%s." % (
                    r["rungs"], s["rows"], s["verified"], s["verify_locally"],
                    "; kept the research on %d rows" % r["kept_research"] if r["kept_research"] else ""))
                _say("  Ladder from %s." % where_words(r["from"].get("capture")))
                if a.check_links:
                    k = check(c, Path(a.out) if a.out else None)
                    _say("  Links: %s" % ", ".join("%s %d" % (x, n) for x, n in sorted(k["tally"].items())))
            return 0
        if a.cmd == "check":
            for c in a.county:
                k = check(c, Path(a.out) if a.out else None)
                _say("%s: %d links opened for %d sources: %s" % (
                    k["folder"], k["links"], k["sources"], ", ".join("%s %d" % (x, n) for x, n in sorted(k["tally"].items()))))
            return 0
        if a.cmd == "refresh":
            if a.baseline:
                r = refresh_baseline(a.state, force=a.force)
                _say("Saved copy rewritten: %d of %d files changed%s." % (
                    len(r["changed"]), r["files"], "; %d refused" % len(r["refused"]) if r["refused"] else ""))
                return 2 if r["refused"] else 0
            t = refresh(a.state)
            _say("Cache refreshed: " + ", ".join("%s %d" % (k, v) for k, v in sorted(t.items())))
            return 0
    except PlaybookError as e:
        _say("county_playbook: " + str(e))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
