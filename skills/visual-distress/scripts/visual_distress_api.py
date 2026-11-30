#!/usr/bin/env python3
"""Visual Distress: driving for dollars from DataSift's own model, on your Open API key.

DataSift scores how distressed a house looks from the street. Its model reads the property's
Google Street View photo and returns a 0 to 100 `visual_distress_score` (higher means more
visibly run down), nine component scores (roof, exterior, windows, overgrowth, a cluttered yard,
looks abandoned, dated, driveway and walks, looks rough overall), two photo checks (photo quality,
house visible) and a one-paragraph explanation. The score lands on the record, where the records
list and saved presets filter on it like any other range. That is driving for dollars without the
driving: score the records you already hold, and work the ones that look rough first.

This module is the whole workflow on the install's own Open API key (REISIFT_API_KEY). It never
logs in, never reads SiftMap detail, and charges nothing without --commit.

    python src/visual_distress_api.py status                               # free
    python src/visual_distress_api.py quote  --list "D4D Top 3000"         # free
    python src/visual_distress_api.py run    --list "D4D Top 3000" --commit --approve 2986
    python src/visual_distress_api.py watch                                # free
    python src/visual_distress_api.py collect --list "D4D Top 3000" --full 200   # free
    python src/visual_distress_api.py report  --list "D4D Top 3000"        # free
    python src/visual_distress_api.py record  --address "123 Example St"   # free

Choosing records: --list and --tag (repeatable, any of, by title), --preset (a saved records
preset, by title), --uuids (comma-separated record ids), --file (a CSV or JSON of record ids or
record links), or --all. Single-family only by default (--any-type to include everything), and
records analysed in the last --fresh-days (365) are never sent again.

THE CONTRACT. Published by DataSift on 2026-11-17 and 2026-11-20 (developers.datasift.ai,
guides/properties#visual-distress-score) and verified live on a production account on 2026-11-30:

  * POST /api/internal/property/visual-distress/ takes the bulk selection shape: {"query":
    {"must": {...}}, "expected_count", "tags", "estimate", "dry_run", "select_all"}. `estimate:
    true` returns {cost, number_of_records, cost_per_record, balance, estimated_seconds} and
    charges nothing; `dry_run` alone returns {count, dry_run}; this module always sends both on a
    quote. A run carries `expected_count`, so the server itself refuses (409
    expected_count_mismatch, nothing charged) a selection that is not exactly the size quoted.
    Other refusals: 409 duplicate_task (the same run is already going), 409 no_records_found, 400
    too_many_items, 400 select_all_required, 400 unknown_body_keys.
  * Each run is an activity of type `visual_distress` in GET /api/internal/activity/?type=
    visual_distress, with meta {total_properties, properties_scored, no_results,
    wrong_property_type, final_cost}. The run response carries no activity id, so this module
    finds its own by time and size.
  * The score is `visual_distress_score` on the record and on every records search row. The
    search filters `visual_distress_score: [min, max]` and `last_visual_distress_date: [from,
    to]`, proven by count against a control (a bogus key is dropped and the search then refuses
    "Filter can't be empty").
  * GET /api/internal/property/{uuid}/visual-distress-results/ returns {score, score_version,
    pano_id, photo_date, analysed_at, result}. `result` holds the component scores FLAT (the
    guide's example shows a `characteristics` object; the live payload does not), plus
    photo_quality_score, house_visible_score, pano_date, status, distress_explanation, year_built
    and the address the model scored.

THE TRAPS, each one measured live:

  * EVERY RECORD A RUN TAKES IS CHARGED, including the ones with no Street View (no_results) and
    the ones that are not a house (wrong_property_type): two runs of 24 and 113 records each
    reported charged_count equal to the whole run. So the default selection is single family
    (any_structure_type "Single Family Residential"), and the report counts what had no imagery.
  * THE ANALYSIS DATE IS A FILTER ONLY. last_visual_distress_date is on neither the record nor the
    search row; you learn when a record was analysed by filtering on a window. That is how a re-run
    skips what was analysed recently, and why a record with no imagery is never paid for twice.
  * THE FULL RESULT EXISTS ONLY FOR RUNS AFTER THE ROUTE SHIPPED. 40 of 40 records scored on
    2026-11-18 and 2026-11-24 answer 404 ("No Visual Distress result for this record") while a
    record scored on 2026-11-30 answers 200. A 404 is "no full result", never "not distressed".
  * any_lists and any_tags in the records search take UUIDS, not titles ("Must be a valid UUID"),
    and tag titles are case sensitive (an account can hold both "Foreclosure" and "foreclosure").
  * `ordering` belongs in the request BODY. In the query string it sorts, but the body's filter is
    then dropped without a word: an ascending sort came back full of unscored records.
  * estimated_seconds is a ceiling: a one-record run quoted 420 seconds and finished in under one
    minute.
  * A photo can be years old. photo_date is the Street View capture month; a 2016 photo describes
    2016. The report shows each photo's age, and a score under the photo checks (photo quality or
    house visible below 50) is flagged rather than trusted.

THE SCALE MOVED. The same model family scored 37,284 Knox and Blount houses through a vendor
gateway in September 2026. On the 63 houses scored both ways the scores correlate at r = 0.93, but
individual houses moved (46 to 73, 52 to 17), so a cut-off chosen on the old scale does not carry
over. score_version names the model; re-score when it changes.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Output goes to output/ in a SiftStack checkout. An installed skill writes to ~/SiftStack instead: its own
# folder is replaced on every plugin update and can be read-only. VISUAL_DISTRESS_OUT overrides both.
_DATA_HOME = ROOT / "output" if (ROOT / "src").is_dir() else Path.home() / "SiftStack"
OUT = Path(os.environ.get("VISUAL_DISTRESS_OUT") or (_DATA_HOME / "visual_distress_api"))

BASE = "https://apiv2.reisift.io"
RUN_PATH = "/api/internal/property/visual-distress/"
RESULTS_PATH = "/api/internal/property/%s/visual-distress-results/"
SEARCH_PATH = "/api/internal/property/"
ACTIVITY_PATH = "/api/internal/activity/?limit=%d&type=visual_distress"
RECORD_LINK = "https://app.reisift.io/records/properties/%s"
PANO_LINK = "https://www.google.com/maps/@?api=1&map_action=pano&pano=%s"
SINGLE_FAMILY = "Single Family Residential"

PAGE = 250
WINDOW = 10000          # the records search refuses offset + limit past this
BATCH = 1000            # DataSift's bulk guide: about 1,000 records a job
MIN_BATCH = 20          # and 20 or more a job; there is no per-record scoring route
FRESH_DAYS = 365
QUALITY_FLOOR = 50      # photo_quality_score or house_visible_score below this: the photo cannot judge the house
OLD_PHOTO_YEARS = 5

# Default bands. They are a starting point, not a truth: the report prints the account's own
# percentiles so the cut can be read off your own records.
BANDS = ((80, 100, "Visibly distressed"), (60, 79, "Worn"), (40, 59, "Some wear"), (0, 39, "Kept up"))

COMPONENTS = (
    ("overall_bad_score", "Looks rough overall"),
    ("abandoned_score", "Looks abandoned"),
    ("bad_roof_score", "Roof"),
    ("bad_exterior_score", "Siding and paint"),
    ("damaged_windows_score", "Windows"),
    ("overgrown_score", "Overgrown"),
    ("cluttered_yard_score", "Cluttered yard"),
    ("bad_driveways_walkways_score", "Driveway and walks"),
    ("aged_outdated_score", "Dated"),
)

_HINT = re.compile(r"available in ([0-9]+)", re.I)
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


class ApiError(RuntimeError):
    def __init__(self, code: int, method: str, path: str, body: str):
        super().__init__("HTTP %s on %s %s: %s" % (code, method, path.split("?")[0], (body or "")[:300]))
        self.code, self.method, self.path, self.body = code, method, path, body or ""

    def json(self) -> dict:
        try:
            got = json.loads(self.body)
            return got if isinstance(got, dict) else {"detail": got}
        except ValueError:
            return {}


class Refused(RuntimeError):
    """A run this module will not start, with the reason a person needs."""


# ----------------------------------------------------------------------------------- the client

def load_env() -> None:
    """KEY=VALUE lines from .env beside the repo or in the current folder, without overriding the
    environment. Stdlib on purpose: an installed skill cannot count on python-dotenv."""
    for p in (ROOT / ".env", Path.cwd() / ".env"):
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


class Client:
    """DataSift on the Open API key. 80 requests a minute at most (the account's limit is 120 a
    minute and 5,000 an hour, shared by every key-based tool on it), 429s waited out on the
    server's own hint, and reads retried on a dropped connection. A write is never retried on a
    dropped connection: the server may have taken it, and a scoring run is charged."""

    def __init__(self, key: str = "", transport=None, min_gap: float = 0.75, sleep=time.sleep):
        self.key = (key or os.environ.get("REISIFT_API_KEY") or "").strip()
        if not self.key and transport is None:
            raise Refused("REISIFT_API_KEY is not set. Put your DataSift Open API key in .env (DataSift: "
                          "Settings, Integrations, Open API).")
        self.transport = transport or self._http
        self.min_gap = min_gap
        self.sleep = sleep
        self._last = 0.0
        self.calls = 0

    def _http(self, method: str, path: str, body, headers: dict):
        data = json.dumps(body).encode() if body is not None else None
        hdrs = {"Authorization": "Api-Key %s" % self.key, "Accept": "application/json",
                "User-Agent": "siftstack-visual-distress/1.0"}
        if data is not None:
            hdrs["Content-Type"] = "application/json"
        hdrs.update(headers or {})
        req = urllib.request.Request(BASE + path, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                raw = r.read().decode("utf-8") or "null"
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")
            retry = e.headers.get("Retry-After") if e.headers else None
            if retry and not _HINT.search(text):
                text = "%s (available in %s seconds)" % (text, retry)
            raise ApiError(e.code, method, path, text) from None

    def call(self, path: str, method: str = "GET", body=None, headers=None, tries: int = 6):
        read = method == "GET" or (headers or {}).get("x-http-method-override") == "GET"
        for attempt in range(tries):
            gap = time.time() - self._last
            if gap < self.min_gap:
                self.sleep(self.min_gap - gap)
            self._last = time.time()
            self.calls += 1
            try:
                return self.transport(method, path, body, headers or {})
            except ApiError as e:
                if e.code == 429 and attempt < tries - 1:
                    m = _HINT.search(e.body)
                    self.sleep(min(int(m.group(1)) + 1 if m else 2 ** attempt, 90))
                    continue
                if e.code in (502, 503, 504) and read and attempt < 3:
                    self.sleep(3 + attempt * 5)
                    continue
                raise
            except OSError:
                if read and attempt < 3:
                    self.sleep(2 + attempt * 4)
                    continue
                raise
        raise RuntimeError("unreachable")

    # ------------------------------------------------------------------ reads
    def search(self, must: dict, limit: int = PAGE, offset: int = 0, ordering: str = "") -> tuple[int, list]:
        body: dict = {"limit": limit, "offset": offset, "query": {"must": must}}
        if ordering:
            body["ordering"] = ordering          # in the body: in the query string it drops the filter
        r = self.call(SEARCH_PATH, "POST", body, headers={"x-http-method-override": "GET"})
        if isinstance(r, list):
            return len(r), r
        return int((r or {}).get("count") or 0), list((r or {}).get("results") or [])

    def count(self, must: dict) -> int:
        return self.search(must, limit=1)[0]

    def record(self, uuid: str) -> dict:
        return self.call("/api/internal/property/%s/" % uuid) or {}

    def results(self, uuid: str) -> dict | None:
        """The full model result, or None when this account holds none for the record (404)."""
        try:
            return self.call(RESULTS_PATH % uuid) or None
        except ApiError as e:
            if e.code == 404:
                return None
            raise

    def activities(self, limit: int = 20) -> list:
        r = self.call(ACTIVITY_PATH % limit)
        rows = r.get("results") if isinstance(r, dict) else r
        return [a for a in rows or [] if isinstance(a, dict) and a.get("type") == "visual_distress"]

    def titles(self, kind: str) -> list[dict]:
        r = self.call("/api/internal/%s/?offset=0&limit=10000&ordering=title" % kind)
        return list(r.get("results") if isinstance(r, dict) else r or [])

    def presets(self) -> dict:
        """title -> saved filter `must` for every records preset (folder listings default to 10 rows,
        so every listing asks for 999)."""
        out = {}
        folders = self.call("/api/internal/filter-preset-folder/?type=properties&limit=999")
        for f in (folders.get("results") if isinstance(folders, dict) else folders) or []:
            got = self.call("/api/internal/filter-preset-folder/%s/filter-preset/?limit=999" % f["uuid"])
            for p in (got.get("results") if isinstance(got, dict) else got) or []:
                must = (p.get("filters") or {}).get("must")
                if must is None:
                    d = self.call("/api/internal/filter-preset/%s/" % p["uuid"]) or {}
                    must = (d.get("filters") or {}).get("must") or {}
                out[p.get("title") or ""] = must
        return out

    # ------------------------------------------------------------------ the action
    def quote(self, uuids: list[str]) -> dict:
        """The price of scoring exactly these records. estimate AND dry_run, so nothing is charged
        and no activity is created even if one of the two were ever ignored."""
        return self.call(RUN_PATH, "POST", {"estimate": True, "dry_run": True,
                                            "query": {"must": {"properties": list(uuids)}}}) or {}

    def start(self, uuids: list[str], tags: list[str] | None = None) -> dict:
        """Charge and queue a scoring run on exactly these records. expected_count makes the server
        refuse, and charge nothing, if the selection is not exactly this size."""
        body: dict = {"query": {"must": {"properties": list(uuids)}}, "expected_count": len(uuids)}
        if tags:
            body["tags"] = list(tags)
        return self.call(RUN_PATH, "POST", body) or {}


# ------------------------------------------------------------------------------- small helpers

def band(score) -> str:
    if score is None:
        return ""
    for lo, hi, name in BANDS:
        if lo <= int(score) <= hi:
            return name
    return ""


def pct(values: list, p: float):
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    k = max(0, min(len(v) - 1, int(round((len(v) - 1) * p))))
    return v[k]


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=str), encoding="utf-8")
    tmp.replace(p)


def money(x) -> str:
    try:
        return "$%s" % format(float(x or 0), ",.2f")
    except (TypeError, ValueError):
        return "$0.00"


def street_of(row: dict) -> str:
    a = row.get("address") or {}
    if isinstance(a, dict):
        return " ".join(str(x) for x in (a.get("street"), a.get("city"), a.get("state"),
                                         a.get("zip5") or a.get("postal_code")) if x)
    return str(a or "")


# ----------------------------------------------------------------- preset date windows (relative)

_UNITS = {"day": 1, "days": 1, "week": 7, "weeks": 7}
_MONTHS = {"month": 1, "months": 1, "quarter": 3, "quarters": 3, "year": 12, "years": 12}


def _months_back(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 - n, 12)
    y += d.year
    m += 1
    last = [31, 29 if (y % 4 == 0 and (y % 100 or y % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(d.day, last))


def _token(tok, anchor: date):
    if tok is None:
        return None
    s = str(tok).strip().lower()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    if s == "today":
        return anchor.isoformat()
    if s == "yesterday":
        return (anchor - timedelta(days=1)).isoformat()
    m = re.fullmatch(r"(?:(\d+)-)?([a-z]+)", s)
    if not m:
        raise ValueError(tok)
    n, unit = int(m.group(1) or 1), m.group(2)
    if unit in _UNITS:
        return (anchor - timedelta(days=n * _UNITS[unit])).isoformat()
    if unit in _MONTHS:
        return _months_back(anchor, n * _MONTHS[unit]).isoformat()
    raise ValueError(tok)


def _relative(v) -> bool:
    if not (isinstance(v, list) and len(v) == 2):
        return False
    for x in v:
        if x is None:
            continue
        if not isinstance(x, str):
            return False
        try:
            _token(x, date(2000, 1, 1))
        except ValueError:
            return False
    return any(isinstance(x, str) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", x) for x in v)


def resolve_windows(must: dict, today: date | None = None) -> dict:
    """A saved preset's relative windows (["36-months", "month"]: the second end is a point counted
    back from today, the first counts back from that point) as the absolute dates the search
    accepts. A preset's own shape (ownerPropertiesOwned, _ui) is flattened the way the search wants."""
    today = today or _today()
    m = copy.deepcopy(must or {})
    opo = m.pop("ownerPropertiesOwned", None)
    if isinstance(opo, dict):
        m.update(opo)
    m.pop("_ui", None)
    for key in list(m):
        v = m[key]
        if isinstance(v, dict) and key == "must_not":
            m[key] = resolve_windows(v, today)
        elif isinstance(v, list) and v and isinstance(v[0], dict) and "options" in v[0]:
            if all(_relative(x.get("options")) for x in v):
                out = []
                for x in v:
                    to = _token(x["options"][1], today)
                    anchor = date.fromisoformat(to) if to else today
                    out.append({**x, "options": [_token(x["options"][0], anchor), to]})
                m[key] = out
        elif _relative(v):
            to = _token(v[1], today)
            anchor = date.fromisoformat(to) if to else today
            m[key] = [_token(v[0], anchor), to]
    return m


# ------------------------------------------------------------------------------- the selection

class Selection:
    """Which records a phase works on, as a records search `must`, and what to say about it."""

    def __init__(self, lists=(), tags=(), preset: str = "", uuids=(), file: str = "", every: bool = False,
                 single_family: bool = True, fresh_days: int = FRESH_DAYS):
        self.lists, self.tags, self.preset = list(lists or []), list(tags or []), preset or ""
        self.uuids, self.file, self.every = [u for u in (uuids or []) if u], file or "", every
        self.single_family, self.fresh_days = single_family, max(0, int(fresh_days))

    @classmethod
    def from_args(cls, a) -> "Selection":
        uuids = []
        for chunk in getattr(a, "uuids", None) or []:
            uuids += [u.strip() for u in str(chunk).split(",") if u.strip()]
        return cls(lists=getattr(a, "list", None) or [], tags=getattr(a, "tag", None) or [],
                   preset=getattr(a, "preset", "") or "", uuids=uuids, file=getattr(a, "file", "") or "",
                   every=bool(getattr(a, "all", False)), single_family=not getattr(a, "any_type", False),
                   fresh_days=getattr(a, "fresh_days", FRESH_DAYS))

    def empty(self) -> bool:
        return not (self.lists or self.tags or self.preset or self.uuids or self.file or self.every)

    def label(self) -> str:
        parts = (["list %s" % ", ".join(self.lists)] if self.lists else []) + \
                (["tag %s" % ", ".join(self.tags)] if self.tags else []) + \
                (["preset %s" % self.preset] if self.preset else []) + \
                (["%d named records" % len(self.uuids)] if self.uuids else []) + \
                (["file %s" % Path(self.file).name] if self.file else []) + \
                (["every record"] if self.every else [])
        return " and ".join(parts) or "nothing chosen"

    def must(self, api: Client) -> dict:
        must: dict = {}
        if self.preset:
            presets = api.presets()
            hit = presets.get(self.preset)
            if hit is None:
                folded = [t for t in presets if t.strip().casefold() == self.preset.strip().casefold()]
                if len(folded) != 1:
                    raise Refused("no records preset titled %r on this account" % self.preset)
                hit = presets[folded[0]]
            must.update(resolve_windows(hit))
        if self.lists:
            must["any_lists"] = sorted(set(must.get("any_lists") or []) | set(_uuids_for(api, "list", self.lists)))
        if self.tags:
            must["any_tags"] = sorted(set(must.get("any_tags") or []) | set(_uuids_for(api, "tag", self.tags)))
        ids = list(self.uuids)
        if self.file:
            ids += read_ids(self.file)
        if ids:
            must["properties"] = sorted(set(ids))
        if self.single_family and "any_structure_type" not in must:
            must["any_structure_type"] = [SINGLE_FAMILY]
        if not must:
            # --all with --any-type: the clean tab of the whole account (an empty filter is refused)
            must["property_type"] = "clean"
        return must


def _uuids_for(api: Client, kind: str, titles: list[str]) -> list[str]:
    """List titles are unique ignoring case and spaces; tag titles are case sensitive, so an exact
    match wins and a case-folded one is used only when it is the only one."""
    rows = api.titles(kind)
    out = []
    for t in titles:
        exact = [r for r in rows if (r.get("title") or "") == t]
        folded = [r for r in rows if (r.get("title") or "").strip().casefold() == t.strip().casefold()]
        hit = exact or (folded if len(folded) == 1 else [])
        if not hit:
            raise Refused("no %s titled %r on this account" % (kind, t))
        out.append(hit[0]["uuid"])
    return out


def read_ids(path: str) -> list[str]:
    """Record ids from a CSV or JSON file: any cell or value holding a record uuid or a record link."""
    p = Path(path)
    if not p.is_file():
        raise Refused("no file at %s" % path)
    text = p.read_text(encoding="utf-8-sig")
    seen, out = set(), []
    for u in _UUID.findall(text):
        u = u.lower()
        if u not in seen:
            seen.add(u)
            out.append(u)
    if not out:
        raise Refused("%s holds no record ids" % p.name)
    return out


TRUNCATED = {"rows": 0}     # rows a selection held past what the search would hand over (said, never hidden)


def all_rows(api: Client, must: dict, cap: int = 200000) -> list[dict]:
    """Every search row for a filter. The search refuses offset + limit past 10,000, so a larger
    selection is read in created-time slices, each split until it fits. One day can hold more than
    10,000 records (a single bulk pull did), so a slice splits down to the hour (the search takes
    datetimes); anything an hour still cannot hand over is counted in TRUNCATED and said by the caller."""
    total = api.count(must)
    if total <= WINDOW:
        return _paged(api, must, min(total, cap))
    out: list[dict] = []
    seen: set = set()

    def walk(lo: datetime, hi: datetime):
        if len(out) >= cap:
            return
        m = dict(must, created=[lo.isoformat(timespec="seconds"), hi.isoformat(timespec="seconds")])
        n = api.count(m)
        if n == 0:
            return
        if n <= WINDOW or hi - lo <= timedelta(hours=1):
            if n > WINDOW:
                TRUNCATED["rows"] += n - WINDOW
            for r in _paged(api, m, min(n, WINDOW)):
                if r.get("uuid") not in seen:
                    seen.add(r.get("uuid"))
                    out.append(r)
            return
        mid = lo + (hi - lo) / 2
        walk(lo, mid)
        walk(mid, hi)

    start = datetime(2010, 1, 1)
    walk(start, datetime.combine(_today() + timedelta(days=1), datetime.min.time()))
    return out[:cap]


def _paged(api: Client, must: dict, n: int, ordering: str = "") -> list[dict]:
    out, off = [], 0
    while off < n and off < WINDOW:
        lim = min(PAGE, n - off, WINDOW - off)
        _, rows = api.search(must, limit=lim, offset=off, ordering=ordering)
        out += rows
        if len(rows) < lim:
            break
        off += lim
    return out


def fresh_window(days: int) -> list[str]:
    t = _today()
    return [(t - timedelta(days=days)).isoformat(), (t + timedelta(days=1)).isoformat()]


def plan(api: Client, sel: Selection) -> dict:
    """The records a run would send: the selection, minus everything analysed in the last
    fresh_days (scored or not: a house with no Street View is charged too, and is not paid for
    twice)."""
    if sel.empty():
        raise Refused("choose records: --list, --tag, --preset, --uuids, --file, or --all")
    must = sel.must(api)
    TRUNCATED["rows"] = 0
    rows = all_rows(api, must)
    if TRUNCATED["rows"]:
        raise Refused("%d records in this selection were created in the same hour past the 10,000 the search hands "
                      "over; narrow it (a list, a tag or a preset) so nothing is quoted short" % TRUNCATED["rows"])
    fresh: set = set()
    if sel.fresh_days and rows:
        fresh = {r.get("uuid") for r in all_rows(api, dict(must, last_visual_distress_date=fresh_window(sel.fresh_days)))}
    send = [r.get("uuid") for r in rows if r.get("uuid") and r.get("uuid") not in fresh]
    scores = {r["uuid"]: r["visual_distress_score"] for r in rows
              if r.get("uuid") and r.get("visual_distress_score") is not None}
    return {"selection": sel.label(), "must": must, "records": len(rows), "analysed_recently": len(fresh & {r.get("uuid") for r in rows}),
            "already_scored": len(scores), "send": send, "scores": scores}


def batches(uuids: list[str], size: int = BATCH) -> list[list[str]]:
    """Jobs of at most `size`, as even as possible, so no job is a tiny tail (the bulk guide asks for
    20 or more records a job)."""
    if not uuids:
        return []
    n = -(-len(uuids) // size)
    per = -(-len(uuids) // n)
    return [uuids[i:i + per] for i in range(0, len(uuids), per)]


def quote_plan(api: Client, p: dict, size: int = BATCH) -> dict:
    """Price every job of a plan. A job whose quote counts fewer records than it holds is refused
    before anything runs: the run would be cut short the same way."""
    jobs, cost, n, secs, unit = [], 0.0, 0, 0, None
    for b in batches(p["send"], size):
        q = api.quote(b)
        got = int(q.get("number_of_records") or 0)
        if got != len(b):
            raise Refused("DataSift prices %d of the %d records in one job (records that are not in the "
                          "account's clean tab, or not visible to this key); nothing was run" % (got, len(b)))
        jobs.append({"uuids": b, "quote": q})
        cost += float(q.get("cost") or 0)
        n += got
        secs += int(q.get("estimated_seconds") or 0)
        unit = q.get("cost_per_record", unit)
    return {"jobs": jobs, "records": n, "cost": round(cost, 2), "cost_per_record": unit,
            "balance": (jobs[-1]["quote"].get("balance") if jobs else None), "estimated_seconds": secs}


def check_run(priced: dict, approve: int | None, max_usd: float | None) -> None:
    """The two gates a person sets: the exact record count they approved, and the most they will
    spend. A free quote still needs the count."""
    if approve is None:
        raise Refused("--approve is required with --commit: the number of records the quote counted (%d)"
                      % priced["records"])
    if int(approve) != priced["records"]:
        raise Refused("the quote counts %d records and --approve says %d; nothing was run (the selection "
                      "changed, or the count was mistyped)" % (priced["records"], int(approve)))
    if priced["cost"] > 0 and (max_usd is None or priced["cost"] > float(max_usd) + 1e-9):
        raise Refused("this run costs %s and --max-usd is %s; nothing was run" % (
            money(priced["cost"]), "not set" if max_usd is None else money(max_usd)))


# ------------------------------------------------------------------------------- the ledger

def _ledger_path() -> Path:
    return OUT / "ledger.json"


def ledger() -> dict:
    return _load(_ledger_path(), {"jobs": []})


def _parse_time(s: str) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def find_activity(api: Client, started: datetime, size: int, claimed: set) -> dict | None:
    """This run's activity: the newest visual_distress activity created after the run started, of
    the run's size, that no earlier job claimed. The run response carries no activity id."""
    for a in api.activities(limit=20):
        made = _parse_time(a.get("created"))
        if not made or made < started - timedelta(seconds=120) or a.get("uuid") in claimed:
            continue
        total = int(a.get("total") or (a.get("meta") or {}).get("total_properties") or 0)
        if total == size:
            return a
    return None


def wait_for(api: Client, job: dict, claimed: set, max_wait: float, every: float = 30.0, say=print) -> dict:
    started = _parse_time(job["started"]) or datetime.now(timezone.utc)
    deadline = time.time() + max_wait
    while True:
        a = find_activity(api, started, len(job["uuids"]), claimed) if not job.get("activity") else \
            next((x for x in api.activities(limit=20) if x.get("uuid") == job["activity"]), None)
        if a:
            job["activity"] = a.get("uuid")
            job["status"] = a.get("status")
            job["meta"] = a.get("meta") or {}
            if a.get("status") in ("complete", "completed", "failed", "error", "cancelled"):
                return job
            say("  job %s: %s, %s of %s done" % (job["activity"][:8], a.get("status"), a.get("processed"), a.get("total")))
        if time.time() >= deadline:
            job["status"] = job.get("status") or "waiting"
            return job
        api.sleep(every)


# ------------------------------------------------------------------------------- the phases

def phase_status(api: Client, a=None, say=print) -> dict:
    scored = api.count({"visual_distress_score": [0, 100]})
    analysed = api.count({"last_visual_distress_date": ["2010-01-01", (_today() + timedelta(days=1)).isoformat()]})
    bands = {name: api.count({"visual_distress_score": [lo, hi]}) for lo, hi, name in BANDS}
    # The feed is not ordered by date (read live: 11-30, 11-18, 11-24), so newest first is made here.
    runs = sorted(api.activities(limit=20), key=lambda r: r.get("created") or "", reverse=True)
    price = None
    _, probe = api.search({"any_structure_type": [SINGLE_FAMILY]}, limit=1)
    if probe:
        price = api.quote([probe[0]["uuid"]])
    out = {"scored": scored, "analysed": analysed, "no_score": max(0, analysed - scored), "bands": bands,
           "runs": [{"uuid": r.get("uuid"), "created": r.get("created"), "status": r.get("status"),
                     "meta": r.get("meta")} for r in runs],
           "price_per_record": (price or {}).get("cost_per_record"), "balance": (price or {}).get("balance")}
    say("Visual Distress on this account")
    say("  scored records: %d; analysed with no score (no Street View or not a house): %d" % (scored, out["no_score"]))
    say("  bands: " + " | ".join("%s %d" % (k, v) for k, v in bands.items()))
    for r in runs[:5]:
        m = r.get("meta") or {}
        say("  run %s %s: %s taken, %s scored, %s no imagery, %s not a house, %s" % (
            (r.get("created") or "")[:10], r.get("status"), m.get("total_properties"), m.get("properties_scored"),
            m.get("no_results"), m.get("wrong_property_type"), money(m.get("final_cost") or m.get("initial_cost"))))
    if price:
        say("  price now: %s a record (live quote, nothing charged); balance %s" % (
            money(price.get("cost_per_record")), money(price.get("balance"))))
    return out


def phase_quote(api: Client, sel: Selection, size: int = BATCH, say=print) -> dict:
    p = plan(api, sel)
    priced = quote_plan(api, p, size) if p["send"] else {"jobs": [], "records": 0, "cost": 0.0,
                                                          "cost_per_record": None, "balance": None,
                                                          "estimated_seconds": 0}
    out = {k: v for k, v in p.items() if k not in ("send", "scores")}
    out.update(to_score=len(p["send"]), jobs=len(priced["jobs"]), cost=priced["cost"],
               cost_per_record=priced["cost_per_record"], balance=priced["balance"],
               estimated_minutes=round(priced["estimated_seconds"] / 60.0, 1))
    _save(OUT / "last_quote.json", dict(out, when=datetime.now(timezone.utc).isoformat()))
    say("Quote for %s (nothing charged)" % p["selection"])
    say("  records: %d (single family only: %s); already scored: %d; analysed in the last %d days: %d" % (
        p["records"], "yes" if sel.single_family else "no", p["already_scored"], sel.fresh_days, p["analysed_recently"]))
    say("  to score: %d in %d job(s); cost %s (%s a record); balance %s; up to %.0f minutes" % (
        out["to_score"], out["jobs"], money(out["cost"]), money(out["cost_per_record"]), money(out["balance"]),
        out["estimated_minutes"]))
    if out["to_score"] and out["to_score"] < MIN_BATCH:
        say("  note: under %d records is a small job; batch records up and score them together when you can" % MIN_BATCH)
    if out["to_score"]:
        say("  to run: add --commit --approve %d%s" % (out["to_score"], (" --max-usd %.2f" % out["cost"]) if out["cost"] else ""))
    return out


def phase_run(api: Client, sel: Selection, approve: int | None, max_usd: float | None, tags=None,
              size: int = BATCH, wait: bool = True, say=print) -> dict:
    p = plan(api, sel)
    if not p["send"]:
        say("Nothing to score in %s: every record was analysed in the last %d days." % (p["selection"], sel.fresh_days))
        return {"selection": p["selection"], "to_score": 0, "jobs": []}
    priced = quote_plan(api, p, size)
    check_run(priced, approve, max_usd)
    book = ledger()
    claimed = {j.get("activity") for j in book["jobs"] if j.get("activity")}
    done = []
    for i, job in enumerate(priced["jobs"], 1):
        entry = {"selection": p["selection"], "uuids": job["uuids"], "quote": job["quote"], "tags": list(tags or []),
                 "started": datetime.now(timezone.utc).isoformat(), "status": "starting"}
        book["jobs"].append(entry)
        _save(_ledger_path(), book)           # the job is on disk before the charge is asked for
        for attempt in range(6):
            try:
                entry["response"] = api.start(job["uuids"], tags)
                break
            except ApiError as e:
                code = e.json().get("code")
                if e.code == 409 and code == "duplicate_task" and attempt < 5:
                    say("  another run is still going; waiting a minute")
                    api.sleep(60)
                    continue
                entry["status"] = "refused"
                entry["error"] = [e.code, e.body[:300]]
                _save(_ledger_path(), book)
                raise Refused("DataSift refused job %d of %d (%s %s); nothing in that job was charged" % (
                    i, len(priced["jobs"]), e.code, code or e.body[:120])) from None
            except OSError as e:
                # The run may have been taken before the connection died, and it is charged, so it is
                # never sent again on its own: watch finds out, and the fresh-days filter keeps a later
                # run from paying for these records twice once DataSift has dated them.
                entry["status"] = "unknown"
                entry["error"] = ["network", str(e)[:200]]
                _save(_ledger_path(), book)
                raise Refused("the connection dropped while job %d of %d was being sent; run `watch` to see "
                              "whether DataSift took it before running again" % (i, len(priced["jobs"]))) from None
        entry["status"] = "queued"
        _save(_ledger_path(), book)
        say("  job %d of %d queued: %d records, %s" % (i, len(priced["jobs"]), len(job["uuids"]),
                                                       money(entry["response"].get("cost"))))
        if wait:
            secs = int(job["quote"].get("estimated_seconds") or 420)
            wait_for(api, entry, claimed, max_wait=max(900, 3 * secs), say=say)
            if entry.get("activity"):
                claimed.add(entry["activity"])
            _save(_ledger_path(), book)
            m = entry.get("meta") or {}
            say("  job %d: %s; %s scored, %s with no Street View, %s not a house" % (
                i, entry.get("status"), m.get("properties_scored"), m.get("no_results"), m.get("wrong_property_type")))
        done.append(entry)
    return {"selection": p["selection"], "to_score": priced["records"], "cost": priced["cost"],
            "jobs": [{"activity": j.get("activity"), "status": j.get("status"), "meta": j.get("meta")} for j in done]}


def phase_watch(api: Client, max_wait: float = 900, say=print) -> list:
    book = ledger()
    open_jobs = [j for j in book["jobs"] if j.get("status") not in ("complete", "completed", "refused", "failed", "error")]
    claimed = {j.get("activity") for j in book["jobs"] if j.get("activity")}
    for j in open_jobs:
        wait_for(api, j, claimed, max_wait=max_wait, say=say)
        if j.get("activity"):
            claimed.add(j["activity"])
        _save(_ledger_path(), book)
        m = j.get("meta") or {}
        say("job %s (%d records, started %s): %s; %s scored, %s no Street View, %s not a house" % (
            (j.get("activity") or "?")[:8], len(j.get("uuids") or []), (j.get("started") or "")[:16], j.get("status"),
            m.get("properties_scored"), m.get("no_results"), m.get("wrong_property_type")))
    if not open_jobs:
        say("no run of this tool is still open")
    return open_jobs


def flags(full: dict | None) -> list[str]:
    """What makes a score worth a second look: a poor photo, a house the camera could not see, an
    old photo, or a model status other than scored."""
    if not full:
        return []
    r = full.get("result") or {}
    out = []
    pq, hv = r.get("photo_quality_score"), r.get("house_visible_score")
    if pq is not None and pq < QUALITY_FLOOR:
        out.append("poor photo")
    if hv is not None and hv < QUALITY_FLOOR:
        out.append("house hard to see")
    age = photo_age_years(full)
    if age is not None and age >= OLD_PHOTO_YEARS:
        out.append("photo %d years old" % int(age))
    if r.get("status") not in (None, "scored"):
        out.append("model status %s" % r.get("status"))
    return out


def photo_age_years(full: dict | None):
    d = (full or {}).get("photo_date") or ((full or {}).get("result") or {}).get("pano_date")
    if not d:
        return None
    try:
        y, m = int(str(d)[:4]), int(str(d)[5:7] or 1)
    except ValueError:
        return None
    t = _today()
    return round((t.year - y) + (t.month - m) / 12.0, 1)


def reasons(full: dict | None, floor: int = 70, top: int = 3) -> list[str]:
    r = (full or {}).get("result") or {}
    got = sorted(((r.get(k), label) for k, label in COMPONENTS if isinstance(r.get(k), (int, float)) and r.get(k) >= floor),
                 reverse=True)
    return [label for _, label in got[:top]]


def phase_collect(api: Client, sel: Selection | None, full: int = 100, refresh_days: int = 30, say=print) -> dict:
    """Every scored record in the selection (or the account), highest first, from search rows, plus
    the full model result for the top `full`. Full results are cached and read again only after
    refresh_days or when the score moved."""
    must: dict = {}
    if sel is not None and not sel.empty():
        # Every scored record in the selection: the single-family default guards what a run pays
        # for, and a record the model already scored is worth reading whatever its structure field.
        wide = copy.copy(sel)
        wide.single_family = False
        must = wide.must(api)
        must.pop("property_type", None)
    must = dict(must, visual_distress_score=[0, 100])
    total = api.count(must)
    rows = _paged(api, must, min(total, WINDOW), ordering="-visual_distress_score")
    cache = _load(OUT / "results.json", {})
    now = datetime.now(timezone.utc)
    got = miss = 0
    for r in rows[:max(0, full)]:
        u = r.get("uuid")
        c = cache.get(u) or {}
        when = _parse_time(c.get("read"))
        fresh = when and (now - when).days < refresh_days and c.get("score") == r.get("visual_distress_score")
        if fresh:
            continue
        res = api.results(u)
        cache[u] = {"read": now.isoformat(), "score": r.get("visual_distress_score"), "full": res}
        got += 1 if res else 0
        miss += 0 if res else 1
    _save(OUT / "results.json", cache)
    scores = []
    for r in rows:
        u = r.get("uuid")
        f = (cache.get(u) or {}).get("full")
        scores.append({"uuid": u, "score": r.get("visual_distress_score"), "band": band(r.get("visual_distress_score")),
                       "address": street_of(r), "dataflik_id": r.get("dataflik_id"),
                       "investor_score": r.get("investor_score"), "status": r.get("status"),
                       "has_phones": r.get("has_phones"), "full": f})
    label = sel.label() if sel and not sel.empty() else "the whole account"
    _save(OUT / "scores.json", {"selection": label, "when": now.isoformat(), "total": total, "rows": scores})
    say("Collected %d scored records in %s%s; full results read now %d, none held %d" % (
        len(scores), label, (" (of %d; the search reads 10,000 at most)" % total) if total > len(scores) else "", got, miss))
    return {"selection": label, "total": total, "rows": len(scores), "full_read": got, "full_missing": miss}


def phase_report(sel: Selection | None, min_score: int = 0, say=print) -> dict:
    data = _load(OUT / "scores.json", {})
    rows = [r for r in data.get("rows") or [] if (r.get("score") or 0) >= min_score]
    if not rows:
        raise Refused("nothing collected yet: run collect first")
    stamp = _today().strftime("%Y%m%d")
    out_csv = OUT / ("visual_distress_%s.csv" % stamp)
    header = ["Rank", "Score", "Band", "Check", "Photo date", "Photo age (years)", "Address", "Why (top parts)",
              "What the model saw", "Investor score", "Has phones", "Record", "Street View", "Model version"]
    table = []
    for i, r in enumerate(rows, 1):
        f = r.get("full") or {}
        res = f.get("result") or {}
        table.append([i, r.get("score"), r.get("band"), "; ".join(flags(f)) or ("ok" if f else "no full result"),
                      f.get("photo_date") or "", photo_age_years(f) if f else "", r.get("address") or res.get("address") or "",
                      ", ".join(reasons(f)), res.get("distress_explanation") or "", r.get("investor_score"),
                      "yes" if r.get("has_phones") else "no", RECORD_LINK % r["uuid"],
                      (PANO_LINK % f["pano_id"]) if f.get("pano_id") else "", f.get("score_version") or ""])
    OUT.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(table)
    scores = [r.get("score") for r in rows]
    summary = {"records": len(rows), "bands": {name: sum(1 for s in scores if band(s) == name) for _, _, name in BANDS},
               "p50": pct(scores, 0.5), "p75": pct(scores, 0.75), "p90": pct(scores, 0.9), "p95": pct(scores, 0.95),
               "full": sum(1 for r in rows if r.get("full")), "flagged": sum(1 for r in rows if flags(r.get("full"))),
               "csv": str(out_csv)}
    xlsx = _workbook(OUT / ("visual_distress_%s.xlsx" % stamp), header, table, summary, data.get("selection") or "")
    if xlsx:
        summary["xlsx"] = str(xlsx)
    say("Report: %d records; %s" % (len(rows), " | ".join("%s %d" % kv for kv in summary["bands"].items())))
    say("  your own cut points: half score %s or less; the top quarter starts at %s, the top tenth at %s" % (
        summary["p50"], summary["p75"], summary["p90"]))
    say("  %s%s" % (out_csv, (" and %s" % xlsx) if xlsx else ""))
    return summary


def _workbook(path: Path, header, table, summary, selection: str):
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font
    except ImportError:
        return None
    wb = Workbook()
    ws = wb.active
    ws.title = "Ranked"
    ws.append(header)
    for row in table:
        ws.append(row)
    for c in ws[1]:
        c.font = Font(bold=True)
    widths = [6, 7, 18, 22, 11, 10, 38, 34, 60, 9, 8, 22, 22, 11]
    for i, w in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = w
    for row in ws.iter_rows(min_row=2):
        row[8].alignment = Alignment(wrap_text=True, vertical="top")
    s = wb.create_sheet("Bands")
    s.append(["Records", summary["records"]])
    s.append(["Selection", selection])
    for name, n in summary["bands"].items():
        s.append([name, n])
    for k in ("p50", "p75", "p90", "p95"):
        s.append(["Score at the %s" % {"p50": "middle", "p75": "top quarter", "p90": "top tenth",
                                         "p95": "top twentieth"}[k], summary[k]])
    s.append(["With a full result", summary["full"]])
    s.append(["Worth a second look", summary["flagged"]])
    h = wb.create_sheet("How to read")
    for line in HOW_TO_READ:
        h.append([line])
    h.column_dimensions["A"].width = 110
    wb.save(path)
    return path


HOW_TO_READ = (
    "Score: 0 to 100 from DataSift's Visual Distress model, read off the property's Google Street View photo. Higher looks more run down.",
    "Bands are a starting point: Visibly distressed 80 and up, Worn 60 to 79, Some wear 40 to 59, Kept up under 40. The Bands sheet shows where your own records fall.",
    "Check: 'poor photo' or 'house hard to see' means the photo could not judge the house; look before you trust the score.",
    "Photo date is when Google took the photo. An old photo describes the house as it was then.",
    "Why: the parts of the score at 70 or more (roof, siding and paint, windows, overgrown, cluttered yard, looks abandoned, dated, driveway and walks).",
    "Street View opens the exact photo the model scored. Record opens the property in DataSift.",
    "A score is a condition signal, not motivation. Work it beside the reasons someone would sell: vacancy, long ownership, an estate, taxes owed.",
    "Never mention the condition of the house in a text, call or letter. The seller should feel found, not judged.",
)


def phase_record(api: Client, uuid: str = "", address: str = "", say=print) -> dict:
    if not uuid and address:
        street = address.split(",")[0].strip()
        _, rows = api.search({"property_type": "clean", "search": "address_prefix:" + street}, limit=10)
        norm = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower())  # noqa: E731
        hits = [r for r in rows if norm((r.get("address") or {}).get("street")) == norm(street)]
        if len(hits) != 1:
            raise Refused("%s matches %d records; give the record id with --uuid" % (street, len(hits)))
        uuid = hits[0]["uuid"]
    if not uuid:
        raise Refused("give --uuid or --address")
    rec = api.record(uuid)
    full = api.results(uuid)
    out = {"uuid": uuid, "score": rec.get("visual_distress_score"), "band": band(rec.get("visual_distress_score")),
           "full": full, "flags": flags(full), "reasons": reasons(full), "link": RECORD_LINK % uuid}
    if out["score"] is None:
        say("%s has no Visual Distress score yet (quote it with: quote --uuids %s)" % (uuid, uuid))
        return out
    say("%s: %s (%s)" % ((rec.get("address") or {}).get("street") or uuid, out["score"], out["band"]))
    if full:
        say("  photo %s (%s years old), model %s; %s" % (full.get("photo_date"), photo_age_years(full),
                                                       full.get("score_version"), "; ".join(out["flags"]) or "photo checks ok"))
        if out["reasons"]:
            say("  why: %s" % ", ".join(out["reasons"]))
        say("  %s" % ((full.get("result") or {}).get("distress_explanation") or ""))
        if full.get("pano_id"):
            say("  Street View: %s" % (PANO_LINK % full["pano_id"]))
    else:
        say("  no full result on this account (scored before the results route shipped, or by another account)")
    return out


# ----------------------------------------------------------------------------------- command line

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="DataSift Visual Distress on your Open API key.")
    ap.add_argument("phase", choices=["status", "quote", "run", "watch", "collect", "report", "record"])
    ap.add_argument("--list", action="append", help="a list title (repeatable: any of)")
    ap.add_argument("--tag", action="append", help="a tag title (repeatable: any of)")
    ap.add_argument("--preset", default="", help="a saved records preset, by title")
    ap.add_argument("--uuids", action="append", help="record ids, comma-separated")
    ap.add_argument("--file", default="", help="a CSV or JSON file of record ids or record links")
    ap.add_argument("--all", action="store_true", help="every record on the account (single family unless --any-type)")
    ap.add_argument("--any-type", action="store_true", help="include records that are not single family (each is charged)")
    ap.add_argument("--fresh-days", type=int, default=FRESH_DAYS, help="skip records analysed in this many days (0: none)")
    ap.add_argument("--batch", type=int, default=BATCH, help="records a job at most (DataSift: about 1,000)")
    ap.add_argument("--commit", action="store_true", help="run: actually start the charged run")
    ap.add_argument("--approve", type=int, help="run: the record count the quote showed")
    ap.add_argument("--max-usd", type=float, help="run: the most this run may cost (needed when the quote is above $0)")
    ap.add_argument("--add-tag", action="append", help="run: a tag DataSift adds to each scored record")
    ap.add_argument("--no-wait", action="store_true", help="run: queue the jobs and return; watch later")
    ap.add_argument("--full", type=int, default=100, help="collect: read the full result for the top N")
    ap.add_argument("--min", type=int, default=0, help="report: lowest score to include")
    ap.add_argument("--uuid", default="", help="record: one record id")
    ap.add_argument("--address", default="", help="record: one street line")
    return ap


def main(argv=None) -> int:
    load_env()
    a = build_parser().parse_args(argv)
    try:
        api = Client()
        sel = Selection.from_args(a)
        if a.phase == "status":
            phase_status(api, a)
        elif a.phase == "quote":
            phase_quote(api, sel, size=a.batch)
        elif a.phase == "run":
            if not a.commit:
                print("dry: this is the quote. Add --commit --approve <count> to start the run.")
                phase_quote(api, sel, size=a.batch)
            else:
                phase_run(api, sel, a.approve, a.max_usd, tags=a.add_tag, size=a.batch, wait=not a.no_wait)
        elif a.phase == "watch":
            phase_watch(api)
        elif a.phase == "collect":
            phase_collect(api, sel if not sel.empty() else None, full=a.full)
        elif a.phase == "report":
            phase_report(sel if not sel.empty() else None, min_score=a.min)
        elif a.phase == "record":
            phase_record(api, uuid=a.uuid, address=a.address)
    except Refused as e:
        print("refused: %s" % e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
