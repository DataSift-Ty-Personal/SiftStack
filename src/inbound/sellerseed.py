"""The seller seed: who actually sold houses to investors in a market, read from the deeds.

Portable: the standard library only, nothing from `agents`, so the community skills can carry it.

Three honest jobs, each shaped by the platform rules (verified 2026-12-07):
  1. Sizing (free). Each investor purchase's deed names the person or company that sold. Their type and a
     few facts on the deed (an estate sold it, a company sold it, the price against the value, how long they
     owned it) say which of the seven seller avatars that sale looks like.
     The shares rank the micro setups and the ad groups: spend first where sellers actually are.
  2. A hashed list of the people who sold to investors (paid, opt-in), built by the seller_seed workflow,
     for a Meta custom audience included in or suggested to a Housing ad set. Never a lookalike (Meta's
     Housing category does not allow one) and never sent to Google (Customer Match takes first-party data
     only, and a list of people who sold to someone else is not first-party).
  3. The install's own prospects (the inbound_audiences stage) hashed the same way.

The contract (CONTRACTS.md section 8):

    SELLER_TYPES, classify_seller(name), avatar_signals(sale), sizing(sales), save_sizing(sizing, market),
    load_sizing(market), META_SCHEMA, meta_row(person), write_meta_file(rows, path)

plus named_people(name) (the living people a deed's seller line names, for a trace) and market_slug(text).

Rules that are load-bearing:
  * A word inside a name never counts: "BANK" inside "WILLBANKS" is not a bank, so every word list is
    matched on whole words (and whole phrases).
  * A trustee's deed is an auction (a foreclosure sale), not a seller lead; a bank, a mortgage agency or a
    government body is not a homeowner either. sizing() leaves them out and counts them with why.
  * County records write LAST FIRST. Two or more people with different surnames are co-owners; a married
    couple sharing a surname ("SAMPLE PAT & DANA") is one household.
  * Nothing here sends anything anywhere. Hashing follows Meta's customer list rules so a file is ready to
    upload once a person releases it.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

SELLER_TYPES = ("estate", "trust", "company", "bank", "government", "trustee", "coowners", "individual")
EXCLUDED_TYPES = ("bank", "government", "trustee")      # not a homeowner: left out of the sizing, counted with why
PEOPLE_TYPES = ("individual", "coowners")
META_SCHEMA = ["EMAIL", "PHONE", "FN", "LN", "CT", "ST", "ZIP", "COUNTRY"]
GENERAL = "general"
# The avatar ids (CONTRACTS.md section 1) and the default launch order; avatars.py holds the copy.
AVATAR_IDS = ("inherited", "landlord", "repairs", "moving", "vacant", "coowned", "deadline")
ORDER = ("inherited", "repairs", "landlord", "vacant", "moving", "coowned", "deadline")
NOT_MEASURED = ("vacant", "deadline")     # no reliable sign on a deed: never given a share from a sizing
REPAIRS_RATIO = 0.60          # bought at or under 60% of the value: the house needed work
MOVING_YEARS = 15             # an individual who owned 15 years or more
LISTED_DAYS = 730             # a failed listing in the two years before the sale (a fact on the sales file, no avatar)

WHY_EXCLUDED = {       # each reads after a count: "3 sold by a lender ..."
    "bank": "sold by a lender, a mortgage agency or a loan servicer (a house taken back, not a homeowner's sale)",
    "government": "sold by a government body",
    "trustee": "sold at a foreclosure auction (a trustee's deed, not a homeowner's sale)",
    "unreadable": "with no seller named on the deed",
}
SIGNAL_WORDS = {
    "inherited": "an estate, heirs or an executor sold it",
    "landlord": "a company sold it, or the seller sold two or more houses",
    "repairs": "it sold at 60% of its value or less",
    "moving": "a person who had owned it 15 years or more sold it",
    "coowned": "two or more owners with different surnames sold it",
    GENERAL: "no sign on the deed beyond a plain sale",
}

# ---------------------------------------------------------------------- word lists (whole words, whole phrases)
_P = lambda text: tuple(text.split())   # noqa: E731  a phrase as a token tuple

COMPANY_WORDS = {
    "LLC", "INC", "CORP", "CORPORATION", "CO", "LP", "LTD", "PROPERTIES", "HOLDINGS", "INVESTMENTS", "HOMES",
    "REALTY", "GROUP", "PARTNERS",
    # modest extras, each a word a person's name does not carry
    "LLP", "PLLC", "COMPANY", "INCORPORATED", "LIMITED", "ENTERPRISES", "VENTURES", "CAPITAL", "DEVELOPMENT",
    "BUILDERS", "CONSTRUCTION", "RENTALS", "MANAGEMENT", "ASSOCIATES", "INVESTORS", "PARTNERSHIP", "EQUITIES",
    "SONS", "CHURCH", "MINISTRIES", "FOUNDATION", "ASSOCIATION", "SOCIETY",
}
COMPANY_PHRASES = [_P("REAL ESTATE")]
BANK_WORDS = {"BANK", "MORTGAGE", "HUD", "SERVICING", "FNMA", "FHLMC", "GNMA", "LENDING", "LOANS", "REO",
              "CERTIFICATES", "CERTIFICATEHOLDERS"}
BANK_PHRASES = [_P("FEDERAL NATIONAL"), _P("FANNIE MAE"), _P("FREDDIE MAC"), _P("GINNIE MAE"),
                _P("SECRETARY OF HOUSING"), _P("VETERANS AFFAIRS"), _P("CREDIT UNION"), _P("LOAN TRUST"),
                _P("ASSET BACKED"), _P("PASS THROUGH"), _P("ASSET TRUST"), _P("ASSETS TRUST"),
                _P("PARTICIPATION TRUST"), _P("SAVINGS AND LOAN")]
GOVERNMENT_WORDS = {"COUNTY"}
GOVERNMENT_PHRASES = [_P("CITY OF"), _P("STATE OF"), _P("UNITED STATES"), _P("HOUSING AUTHORITY"), _P("TOWN OF"),
                      _P("COMMONWEALTH OF"), _P("DEPARTMENT OF"), _P("DEPT OF"), _P("BOARD OF EDUCATION")]
TRUST_WORDS = {"TRUST", "TRUSTEE", "TRUSTEES", "TR", "TRS", "TTEE", "TTEES", "TRST", "REVOCABLE", "COTRUSTEE",
               "COTRUSTEES", "COTR"}
TRUST_PHRASES = [_P("LIVING TRUST"), _P("FAMILY TRUST")]
# The grantor of a trustee's deed: a substitute or successor trustee selling at auction.
TRUSTEE_PHRASES = [_P("SUBSTITUTE TRUSTEE"), _P("SUB TRUSTEE"), _P("SUBST TRUSTEE"), _P("SUBSTITUTE TR"),
                   _P("SUCCESSOR TRUSTEE"), _P("SUCCESSOR TR")]
ESTATE_WORDS = {"HEIRS", "EXECUTOR", "EXECUTRIX", "EXECUTORS", "ADMINISTRATOR", "ADMINISTRATRIX",
                "ADMINISTRATORS", "DECEASED", "DECD"}
ESTATE_PHRASES = [_P("ESTATE OF"), _P("EST OF"), _P("PERSONAL REPRESENTATIVE"), _P("HEIR OF"), _P("HEIR AT LAW")]
ROLE_WORDS = {"EXECUTOR", "EXECUTRIX", "EXECUTORS", "ADMINISTRATOR", "ADMINISTRATRIX", "ADMINISTRATORS", "HEIR"}
ROLE_PHRASES = [_P("PERSONAL REPRESENTATIVE")]
# Words that join or decorate a name and are never part of one.
NOISE = {"ETAL", "ET", "AL", "ETUX", "UX", "ETVIR", "VIR", "JR", "SR", "II", "III", "IV", "MR", "MRS", "MS", "DR",
         "THE", "LIFE", "TENANT", "TENANTS", "JTWROS", "WROS", "JT", "TEN", "TIC"}
SPLITTERS = {"AND", "&"}
STOP_BEFORE_ROLE = {"BY", "OF", "EST", "ESTATE", "AND", "&", "AS", "FOR", "THE"}
_APOSTROPHES = ("'", chr(0x2019), "`")
_DOTTED = {("L", "L", "C"): "LLC", ("L", "L", "P"): "LLP", ("P", "L", "L", "C"): "PLLC", ("I", "N", "C"): "INC"}

STATES = {
    "alabama": "al", "alaska": "ak", "arizona": "az", "arkansas": "ar", "california": "ca", "colorado": "co",
    "connecticut": "ct", "delaware": "de", "district of columbia": "dc", "florida": "fl", "georgia": "ga",
    "hawaii": "hi", "idaho": "id", "illinois": "il", "indiana": "in", "iowa": "ia", "kansas": "ks",
    "kentucky": "ky", "louisiana": "la", "maine": "me", "maryland": "md", "massachusetts": "ma",
    "michigan": "mi", "minnesota": "mn", "mississippi": "ms", "missouri": "mo", "montana": "mt",
    "nebraska": "ne", "nevada": "nv", "new hampshire": "nh", "new jersey": "nj", "new mexico": "nm",
    "new york": "ny", "north carolina": "nc", "north dakota": "nd", "ohio": "oh", "oklahoma": "ok",
    "oregon": "or", "pennsylvania": "pa", "rhode island": "ri", "south carolina": "sc", "south dakota": "sd",
    "tennessee": "tn", "texas": "tx", "utah": "ut", "vermont": "vt", "virginia": "va", "washington": "wa",
    "west virginia": "wv", "wisconsin": "wi", "wyoming": "wy", "puerto rico": "pr",
}
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


# ---------------------------------------------------------------------- reading a seller name
def _clean_upper(name: str) -> str:
    s = str(name or "")
    for a in _APOSTROPHES:
        s = s.replace(a, "")
    s = s.upper()
    s = re.sub(r"(?<=[A-Z])-(?=[A-Z])", "", s)      # SAMPLE-EXAMPLE is one surname
    s = s.replace("&", " & ")
    return re.sub(r"[^A-Z0-9&]+", " ", s).strip()


def tokens(name: str) -> list[str]:
    """The name as whole upper-case words: punctuation gone, 'L.L.C.' read as LLC, 'CO TRUSTEE' as COTRUSTEE."""
    raw = _clean_upper(name).split()
    out: list[str] = []
    i = 0
    while i < len(raw):
        hit = False
        for pat, word in _DOTTED.items():
            if tuple(raw[i:i + len(pat)]) == pat:
                out.append(word)
                i += len(pat)
                hit = True
                break
        if hit:
            continue
        if raw[i] == "CO" and i + 1 < len(raw) and raw[i + 1] in ("TRUSTEE", "TRUSTEES", "TR"):
            out.append("CO" + raw[i + 1])
            i += 2
            continue
        out.append(raw[i])
        i += 1
    return out


def _has(toks: list[str], phrase: tuple) -> bool:
    n = len(phrase)
    return any(tuple(toks[i:i + n]) == phrase for i in range(len(toks) - n + 1))


def _find(toks: list[str], phrase: tuple) -> int:
    n = len(phrase)
    for i in range(len(toks) - n + 1):
        if tuple(toks[i:i + n]) == phrase:
            return i
    return -1


def _any(toks: list[str], words: set, phrases: list) -> bool:
    return bool(set(toks) & words) or any(_has(toks, p) for p in phrases)


def _deed_of_trust(toks: list[str]) -> list[str]:
    """The words with 'DEED OF TRUST' taken out: a foreclosure grantor line names the deed of trust it acts
    under, and that TRUST is not a trust selling a house."""
    out, i = [], 0
    while i < len(toks):
        if tuple(toks[i:i + 3]) == ("DEED", "OF", "TRUST"):
            i += 3
            continue
        out.append(toks[i])
        i += 1
    return out


def _is_company(toks: list[str]) -> bool:
    return _any(toks, COMPANY_WORDS, COMPANY_PHRASES)


def _is_estate(toks: list[str]) -> bool:
    if _any(toks, ESTATE_WORDS, ESTATE_PHRASES):
        return True
    for i, t in enumerate(toks):
        if t not in ("ESTATE", "EST"):
            continue
        before = toks[i - 1] if i else ""
        if before in ("REAL", "LIFE"):           # REAL ESTATE is a business word; a LIFE ESTATE is a living person's
            continue
        if t == "EST" and i != len(toks) - 1:    # EST abbreviates estate at the end of a county line only
            continue
        if t == "ESTATE" and _is_company(toks):  # SAMPLE ESTATE BUYERS LLC is a company
            continue
        return True
    return False


def _parts(name: str) -> list[list[str]]:
    """The people a name joins with AND, & or a semicolon, each as its words with the noise taken out."""
    upper = _clean_upper(str(name or "").replace(";", " AND "))
    out, cur = [], []
    for t in upper.split():
        if t in SPLITTERS:
            if cur:
                out.append(cur)
            cur = []
            continue
        cur.append(t)
    if cur:
        out.append(cur)
    return [[t for t in p if t not in NOISE] for p in out if any(t not in NOISE for t in p)]


def _county_style(name: str) -> bool:
    """County records are written in capitals, LAST FIRST. A name with lower-case letters is natural order."""
    letters = [c for c in str(name or "") if c.isalpha()]
    return bool(letters) and not any(c.islower() for c in letters)


def _surname_candidates(part: list[str], county: bool) -> set[str]:
    words = [t for t in part if len(t) > 1]
    if len(words) < 2:
        return set()
    return {words[0], words[-1]} if county else {words[-1]}


def _coowners(name: str) -> bool:
    parts = _parts(name)
    if len(parts) < 2:
        return False
    county = _county_style(name)
    sets = [s for s in (_surname_candidates(p, county) for p in parts) if s]
    if len(sets) < 2:
        return False                              # a single word inherits the shared surname: one household
    common = set.intersection(*sets)
    return not common


def classify_seller(name: str) -> str:
    """One of SELLER_TYPES for a deed's seller line, or '' when there is no name to read. Checked in this
    order: trustee, estate, bank, government, trust, company, co-owners, individual."""
    toks = tokens(name)
    if not toks:
        return ""
    plain = _deed_of_trust(toks)
    trust_word = bool(set(plain) & {"TRUST", "REVOCABLE", "LIVING", "FAMILY"})
    if _has(plain, ("SUBSTITUTE", "TRUSTEE")) or _has(plain, ("SUB", "TRUSTEE")) or _has(plain, ("SUBST", "TRUSTEE")) \
            or _has(plain, ("SUBSTITUTE", "TR")):
        return "trustee"
    if (_has(plain, ("SUCCESSOR", "TRUSTEE")) or _has(plain, ("SUCCESSOR", "TR"))) and not trust_word:
        return "trustee"
    if _is_estate(plain):
        return "estate"
    if _any(plain, BANK_WORDS, BANK_PHRASES):
        return "bank"
    if _is_company(plain) and ("TRUSTEE" in plain or "TR" in plain) and not trust_word:
        return "trustee"                         # a firm acting as trustee of a deed of trust: an auction
    if _any(plain, GOVERNMENT_WORDS, GOVERNMENT_PHRASES) and not _is_company(plain):
        return "government"
    if _any(plain, TRUST_WORDS, TRUST_PHRASES):
        return "trust"
    if _is_company(plain):
        return "company"
    if _coowners(name):
        return "coowners"
    return "individual"


def _person_from(part: list[str], county: bool, surname: str = "") -> tuple[str, str] | None:
    words = [t for t in part if t not in NOISE and not t.isdigit()]
    if not words:
        return None
    if len(words) == 1:
        if not surname or len(words[0]) < 2:
            return None
        return words[0].title(), surname.title()
    if county:
        last, rest = words[0], words[1:]
    else:
        last, rest = words[-1], words[:-1]
    first = next((w for w in rest if len(w) > 1), "")
    if not first or len(last) < 2:
        return None
    return first.title(), last.title()


def named_people(name: str) -> list[tuple[str, str]]:
    """The living people a seller line names, as (first, last): each owner of an individual or co-owner line,
    and the person an estate's line names as its executor, administrator, personal representative or heir.
    Nobody for a company, a bank, a government body, a trustee's deed, a trust or an unnamed estate ('ESTATE
    OF ...', 'HEIRS OF ...'): the person an estate is named for has died."""
    kind = classify_seller(name)
    county = _county_style(name)
    out: list[tuple[str, str]] = []
    if kind in PEOPLE_TYPES:
        surname = ""
        for p in _parts(name):
            got = _person_from(p, county, surname)
            if got:
                out.append(got)
                surname = surname or got[1]
    elif kind == "estate":
        toks = tokens(name)
        pos = -1
        for i, t in enumerate(toks):
            if t in ROLE_WORDS and not (t == "HEIR" and i + 1 < len(toks) and toks[i + 1] not in ("OF", "AT", "TO")):
                pos = i
                break
        if pos < 0:
            for ph in ROLE_PHRASES:
                pos = _find(toks, ph)
                if pos >= 0:
                    break
        if pos > 0:
            seg = []
            for t in reversed(toks[:pos]):
                if t in STOP_BEFORE_ROLE:
                    break
                if t not in NOISE:
                    seg.insert(0, t)
            if len(seg) > 3:
                seg = seg[-2:]
            if set(seg) & (COMPANY_WORDS | BANK_WORDS | GOVERNMENT_WORDS | TRUST_WORDS):
                seg = []                         # a bank or a firm acting as executor is not a person to trace
            got = _person_from(seg, county) if len(seg) >= 2 else None
            if got:
                out.append(got)
    seen, uniq = set(), []
    for f, l in out:
        k = (f.lower(), l.lower())
        if k not in seen:
            seen.add(k)
            uniq.append((f, l))
    return uniq


# ---------------------------------------------------------------------- the avatar signals
def _day(v) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        try:
            secs = float(v) / (1000.0 if float(v) > 1e11 else 1.0)
            return datetime.fromtimestamp(secs, tz=timezone.utc).date()
        except (OverflowError, OSError, ValueError):
            return None
    s = str(v).strip()[:10]
    try:
        return date.fromisoformat(s)
    except ValueError:
        pass
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", str(v).strip())
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
    return None


def _num(v) -> float:
    if isinstance(v, bool):
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v or "").replace("$", "").replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def tenure_years(sale: dict) -> float | None:
    a, b = _day(sale.get("prev_sale_date")), _day(sale.get("sale_date"))
    if not a or not b or b < a:
        return None
    return round((b - a).days / 365.25, 1)


def avatar_signals(sale: dict) -> list[str]:
    """The avatars one investor purchase looks like, from its deed (CONTRACTS.md section 1):
        inherited  the seller is an estate, heirs or an executor
        landlord   the seller is a company, or sold two or more houses (owner_count)
        repairs    the price was at or under 60% of the value
        moving     an individual who owned 15 years or more
        coowned    two or more seller names with different surnames
    vacant and deadline have no reliable sign on a deed and are never returned. A bank, a government body,
    a trustee's deed or a deed with no seller name returns nothing: it is not a homeowner's sale.
    `sale` may carry `seller_type` already worked out; otherwise the name is classified here."""
    t = sale.get("seller_type") or classify_seller(sale.get("seller_name") or "")
    if not t or t in EXCLUDED_TYPES:
        return []
    got = set()
    if t == "estate":
        got.add("inherited")
    if t == "company" or int(_num(sale.get("owner_count"))) >= 2:
        got.add("landlord")
    price, value = _num(sale.get("price")), _num(sale.get("value"))
    if price > 0 and value > 0 and price <= REPAIRS_RATIO * value:
        got.add("repairs")
    years = tenure_years(sale)
    if t == "individual" and years is not None and years >= MOVING_YEARS:
        got.add("moving")
    if t == "coowners":
        got.add("coowned")
    return [a for a in ORDER if a in got]


def sizing(sales: list[dict], *, county: str = "", as_of=None, market: str = "") -> dict:
    """Shares by avatar over the sales with a readable homeowner seller. A sale may signal several avatars; a
    sale with none counts toward 'general'. Banks, government bodies, trustee's deeds and deeds with no seller
    are left out and counted under 'excluded' with why.

        {"as_of", "county", "market", "sample", "readable", "excluded": {type: {"count", "why"}},
         "shares": {avatar_id: 0..1}, "counts": {avatar_id: n}, "seller_types": {type: n},
         "not_measured": ["vacant", "deadline"]}
    """
    excluded: Counter = Counter()
    counts: Counter = Counter()
    types: Counter = Counter()
    readable = 0
    for s in sales or []:
        t = s.get("seller_type") or classify_seller(s.get("seller_name") or "")
        if not t:
            excluded["unreadable"] += 1
            continue
        types[t] += 1
        if t in EXCLUDED_TYPES:
            excluded[t] += 1
            continue
        readable += 1
        sig = avatar_signals(dict(s, seller_type=t))
        for a in sig:
            counts[a] += 1
        if not sig:
            counts[GENERAL] += 1
    shares = {}
    if readable:
        for a in list(ORDER) + [GENERAL]:
            if counts.get(a):
                shares[a] = round(counts[a] / float(readable), 4)
    day = _day(as_of) or date.today()
    return {"as_of": day.isoformat(), "county": county, "market": market, "sample": len(sales or []),
            "readable": readable,
            "excluded": {k: {"count": n, "why": WHY_EXCLUDED.get(k, "")} for k, n in sorted(excluded.items())},
            "shares": shares, "counts": dict(counts), "seller_types": dict(types),
            "not_measured": list(NOT_MEASURED)}


def ranked_ids(s: dict | None) -> list[str]:
    """The launch order from a sizing alone: the largest share first, ties by ORDER, unmeasured after. The
    avatars module's ranked() is the one to call; this is its stand-in where that module is not shipped."""
    shares = (s or {}).get("shares") or {}
    have = [a for a in ORDER if shares.get(a)]
    have.sort(key=lambda a: (-float(shares.get(a) or 0), ORDER.index(a)))
    return have + [a for a in ORDER if a not in have]


# ---------------------------------------------------------------------- where the files live
def market_slug(text: str) -> str:
    """'Knox, TN' -> 'knox_tn'; '' -> 'market'."""
    s = re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")
    return s or "market"


def base_dir(data_dir=None) -> Path:
    """INBOUND_DATA_DIR, else AGENTS_DATA_DIR (the contract's two places), else the checkout's output folder,
    else ~/SiftStack/inbound for a skill installed on its own."""
    if data_dir:
        return Path(data_dir)
    for k in ("INBOUND_DATA_DIR", "AGENTS_DATA_DIR"):
        v = (os.environ.get(k) or "").strip()
        if v:
            return Path(v)
    here = Path(__file__).resolve()
    if len(here.parents) > 2 and (here.parents[2] / "src").is_dir():
        return here.parents[2] / "output" / "agents" / "inbound"
    return Path.home() / "SiftStack" / "inbound"


def seed_dir(market: str = "", data_dir=None) -> Path:
    d = base_dir(data_dir) / "seller_seed"
    return d / market_slug(market) if market else d


def save_sizing(sizing: dict, market: str, data_dir=None) -> str:
    """Write a sizing to <base>/seller_seed/<market>/sizing_<as_of>.json and return the path."""
    day = str((sizing or {}).get("as_of") or date.today().isoformat())[:10]
    d = seed_dir(market or (sizing or {}).get("market") or (sizing or {}).get("county") or "", data_dir)
    d.mkdir(parents=True, exist_ok=True)
    p = d / ("sizing_%s.json" % day)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(sizing, indent=1, default=str), encoding="utf-8", newline="\n")
    tmp.replace(p)
    return str(p)


def load_sizing(market: str = "", data_dir=None) -> dict | None:
    """The newest sizing for a market, or the newest of any market when market is ''. None when there is none."""
    root = seed_dir("", data_dir)
    if market:
        files = sorted((root / market_slug(market)).glob("sizing_*.json"))
    else:
        files = sorted(root.glob("*/sizing_*.json"), key=lambda p: (p.name, p.stat().st_mtime))
    for p in reversed(files):
        try:
            got = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(got, dict):
            return got
    return None


# ---------------------------------------------------------------------- Meta's customer list hashing
def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest() if text else ""


def _hashed(v) -> str:
    s = str(v or "").strip().lower()
    return s if _HEX64.match(s) else ""


def norm_email(v) -> str:
    e = str(v or "").strip().lower()
    return e if re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", e) else ""


def norm_phone(v, country: str = "us") -> str:
    """Digits with the country code, no plus, no leading zeros: '(865) 555-0101' -> '18655550101'. An
    extension is cut off first. A US number that is not 10 digits (or 11 with the 1) reads as missing."""
    s = re.split(r"(?i)(?:ext\.?|extension|x)\s*\d+\s*$", str(v or "").strip())[0]
    d = re.sub(r"\D", "", s).lstrip("0")
    if (country or "us").lower() == "us":
        if len(d) == 10:
            d = "1" + d
        return d if len(d) == 11 and d.startswith("1") else ""
    return d if len(d) >= 8 else ""


def norm_name(v) -> str:
    """Lower case letters only (UTF-8 letters kept), no spaces or punctuation."""
    return "".join(ch for ch in str(v or "").strip().lower() if ch.isalpha())


def norm_city(v) -> str:
    return re.sub(r"[^a-z]", "", str(v or "").lower())


def norm_state(v) -> str:
    s = str(v or "").strip().lower()
    s = STATES.get(s, s)
    return s if re.fullmatch(r"[a-z]{2}", s) else ""


def norm_zip(v, country: str = "us") -> str:
    d = re.sub(r"\D", "", str(v or "").strip().split("-")[0])
    if (country or "us").lower() != "us":
        return str(v or "").strip().lower().replace(" ", "")
    if len(d) == 4:                                 # a spreadsheet dropped the leading zero (02134 -> 2134)
        d = "0" + d
    return d[:5] if len(d) >= 5 else ""


def norm_country(v) -> str:
    s = str(v or "us").strip().lower()
    if s in ("usa", "united states", "united states of america"):
        s = "us"
    return s if re.fullmatch(r"[a-z]{2}", s) else ""


def _pick(person: dict, *keys):
    for k in keys:
        v = person.get(k)
        if v not in (None, ""):
            return v
    return ""


def meta_row(person: dict) -> list[str]:
    """One row in META_SCHEMA order, each value normalized and hashed by Meta's customer list rules
    (SHA-256, lower-case hex; COUNTRY hashed too). A missing value stays ''. A value that is already a
    64-character hex hash passes through as it is.

    person keys: email, phone, first, last, city, state, zip, country (default us); first_name/fn,
    last_name/ln, ct, st, postal_code also read."""
    p = person or {}
    country = norm_country(_pick(p, "country") or "us")
    raw = {
        "EMAIL": _pick(p, "email"),
        "PHONE": _pick(p, "phone"),
        "FN": _pick(p, "first", "first_name", "fn"),
        "LN": _pick(p, "last", "last_name", "ln"),
        "CT": _pick(p, "city", "ct"),
        "ST": _pick(p, "state", "st"),
        "ZIP": _pick(p, "zip", "postal_code"),
    }
    norm = {"EMAIL": norm_email, "PHONE": lambda v: norm_phone(v, country), "FN": norm_name, "LN": norm_name,
            "CT": norm_city, "ST": norm_state, "ZIP": lambda v: norm_zip(v, country)}
    out = []
    for key in META_SCHEMA:
        if key == "COUNTRY":
            out.append(sha256(country))
            continue
        v = raw[key]
        out.append(_hashed(v) or sha256(norm[key](v)))
    return out


def usable(row: list[str]) -> bool:
    """A row Meta can match: an email, a phone, or a first and last name with a ZIP or a city and state."""
    r = dict(zip(META_SCHEMA, list(row) + [""] * (len(META_SCHEMA) - len(row))))
    if r["EMAIL"] or r["PHONE"]:
        return True
    return bool(r["FN"] and r["LN"] and (r["ZIP"] or (r["CT"] and r["ST"])))


def write_meta_file(rows: list[list[str]], path) -> int:
    """Write hashed rows under the META_SCHEMA header (LF line endings), each row once, leaving out a row Meta
    cannot match. Returns how many rows were written."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    seen, kept = set(), []
    for r in rows or []:
        t = tuple(str(x or "") for x in list(r)[:len(META_SCHEMA)])
        t = t + ("",) * (len(META_SCHEMA) - len(t))
        if t in seen or not usable(list(t)):
            continue
        seen.add(t)
        kept.append(t)
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(META_SCHEMA)
        w.writerows(kept)
    return len(kept)


def read_meta_file(path) -> list[list[str]]:
    """The rows of a file write_meta_file wrote (the header left out)."""
    with Path(path).open(newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    if rows and rows[0] == META_SCHEMA:
        rows = rows[1:]
    return [list(r) for r in rows if r]


def file_sha256(path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
