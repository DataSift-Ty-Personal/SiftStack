"""seller_seed: who actually sold houses to investors in this market, from the SiftMap deeds (Penn's workflow,
team/roster.yaml).

Three steps, the first two free:
  a. Counts. One SiftMap search per investor transaction type (pending, wholesale, wholetail, rental, flip)
     over the last `months` in the county, on the install's Open API key. Counts are free.
  b. A capped sample of deed reads, spread over the types by their share, never more than `sample` a run and
     inside the deal workflows' shared day budget of SiftMap detail reads (AGENTS_DEAL_READS_PER_DAY). DataSift's
     acceptable use forbids detail pulls in volume without adding the records, so the cap is the point. Each
     read is kept 30 days under the runs folder, so asking again reads only what is new.
     Who the homeowner was: for the hold types the investor still owns the house, so the homeowner is the
     seller on the last sale; for a flip the last sale is the investor's resale to a retail buyer, so the
     homeowner is the seller on the deed BEFORE it (sale_history is newest first). A flip of a house built
     after that earlier deed sold land, not a house, and is left out.
  c. The sizing (inbound/sellerseed.py): each sale's seller typed (estate, company, co-owners, a person; a
     bank, a government body or a trustee's deed left out with why) and signed with the avatars its deed
     shows; the shares go to the avatars' launch order, saved where the avatars report and the micro setups
     read them. Files: the sizing as JSON and the sampled sales as a CSV with no contact data, naming a
     seller only when it is an organization (never a person, co-owners, an estate or a family trust).

  d. Only with trace yes: the people who sold (individuals and co-owners only; never a company, bank,
     government body, trustee or trust, and never an estate: an executor or heir on that list would tell Meta
     about a death in the family, which its Business Tools terms bar, so estates count in the sizing and
     nowhere else) are quoted first:
     SmartSkip at its price a hit (the autopilot's own client and order book, so a paid order is never bought
     twice) plus Trestle Real Contact on each number (about $0.03 a name and number pair). On a live task, with
     the quote under max_usd and inside the day caps, each person is traced at the sold house's address, only
     the numbers Real Contact matches to the person's name are kept, and the hashed file
     (meta_seed_<market>_<date>.csv) is staged as a meta_audience batch under the inbound_audiences stage for a
     person to release. A dry task gives the quote and what would happen.

Platform rules said in every reply that mentions the list (verified 2026-12-07): no Google file (Customer Match
takes first-party data only, and a list of people who sold to someone else is not first-party), no lookalike
(Meta's Housing category does not allow one), and the use: a custom audience included in or suggested to a
Housing ad set once Meta shows it eligible. It never creates a DataSift record and never writes to the account.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .. import config, store
from . import quick_screen as qs

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import profile as profile_mod  # noqa: E402
from inbound import sellerseed  # noqa: E402

NAME = "seller_seed"
STAGE_ID = "inbound_audiences"   # the playbook stage a seed upload is released under (release.rule reads it)
SIFTMAP = None        # siftmap_standalone.SiftMapClient (search, get_detail); None uses quick_screen.siftmap()
SKIP = None           # a SmartSkip source shaped like autopilot.sources.SmartSkip; None builds SeedSkip
REAL_CONTACT = None   # (key, name, phone, state) -> Trestle Real Contact answer; None uses deal_buyer_dp._real_contact
PROFILE = None        # the selftest's invented profile; None reads inbound.profile.load()
NOW = None            # the selftest pins the clock

K_TXN = "extra_last_sale_investor_transaction_type"
HOLD_TYPES = ("pending", "wholesale", "wholetail", "rental")
EXIT_TYPES = ("flip",)
TYPES = HOLD_TYPES + EXIT_TYPES
PAGE = 250
DEED_DAYS = 30
TRACE_DAYS = 90             # a person traced inside this many days is reused, never bought again
SMARTSKIP_HIT = 0.15
PHONES_PER_PERSON = 3       # the quote's guess at the numbers a person comes back with (each one Real Contact check)
VERIFY_MAX = 5              # numbers checked a person at most
FAILED_MLS = ("fail", "expire", "withdr", "cancel")
FALLBACK_NAMES = {"inherited": "Inherited house", "landlord": "Rental with tenants", "repairs": "Needs work",
                  "moving": "Moving on", "vacant": "Empty house", "coowned": "Co-owned house",
                  "deadline": "A date to sell by", "general": "General"}
RULES_LINE = ("No Google file: Customer Match takes first-party data only, and a list of people who sold to someone "
              "else is not first-party. No lookalike: Meta's Housing category does not allow one. The use: a custom "
              "audience included in, or suggested to, a Housing ad set once Meta shows it eligible (confirm in Ads "
              "Manager).")


# ---------------------------------------------------------------------- small helpers
def _profile() -> dict:
    return PROFILE if PROFILE is not None else profile_mod.load()


def _now() -> datetime:
    return NOW or datetime.now(timezone.utc)


def _yes(v) -> bool:
    return str(v or "").strip().lower() in ("yes", "y", "true", "1", "on")


def _int_in(v, default: int, lo: int, hi: int) -> int:
    try:
        n = int(float(str(v).strip())) if str(v or "").strip() else default
    except ValueError:
        n = default
    return max(lo, min(hi, n))


def _stable(text: str) -> int:
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:12], 16)


def _save(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(obj, default=str), encoding="utf-8", newline="\n")
    tmp.replace(p)


def _load(p: Path, default):
    try:
        got = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    return got if isinstance(got, type(default)) else default


def _day(v) -> date | None:
    return sellerseed._day(v)


def names() -> dict:
    try:
        from inbound import avatars
        got = avatars.names()
        return dict(FALLBACK_NAMES, **{k: v for k, v in (got or {}).items() if v})
    except Exception:  # noqa: BLE001  (the avatars module lands with builder A; the short names stand in)
        return dict(FALLBACK_NAMES)


def launch_order(sizing: dict) -> list[str]:
    try:
        from inbound import avatars
        got = list(avatars.ranked(sizing))
        if got:
            return got
    except Exception:  # noqa: BLE001
        pass
    return sellerseed.ranked_ids(sizing)


def default_county(p: dict) -> str:
    area = (p or {}).get("service_area") or {}
    counties = [str(c).strip() for c in area.get("counties") or [] if str(c).strip()]
    if not counties:
        return ""
    st = str(area.get("state") or "").strip()
    return "%s, %s" % (counties[0], st) if st else counties[0]


def county_of(text: str) -> tuple[str, str, str] | None:
    """(fips, name, state) for 'Knox, TN', 'Knox County, Tennessee' or '47093'; None when it is not found."""
    try:
        from curative_engine.counties import resolve
        c = resolve(text)
        if c.fips and c.state:
            return c.fips, c.name, c.state
    except Exception:  # noqa: BLE001
        pass
    return None


def county_address(fips: str, name: str, state: str) -> dict:
    """The county block SiftMap's search takes: the bare county name in "search" (verified by count delta: "Knox"
    returns the county, "Knox County, TN" returns nothing)."""
    try:
        from enterprise_prospects import county_address as ep
        return ep(fips, name, state)
    except Exception:  # noqa: BLE001
        title = "%s County, %s" % (name, state)
        return {"state": state, "title": title, "value": title, "county": name, "searchType": "county",
                "counties": [{"fips": fips, "county_name": name}], "search": name, "type": "county"}


def world() -> list:
    try:
        from enterprise_prospects import WORLD
        return WORLD
    except Exception:  # noqa: BLE001
        return [{"lon": -17.89461189115002, "lat": 72.08452694723852}, {"lon": -17.89461189115002, "lat": -13.881763595427103},
                {"lon": -163.30518783395442, "lat": -13.881763595427103}, {"lon": -163.30518783395442, "lat": 72.08452694723852}]


def search_body(fips: str, name: str, state: str, txn: str, since: str, result_index: int = 1) -> dict:
    """The investor transaction type goes as a LIST (a comma string is refused); result_index is a row offset,
    not a page number; an unknown filter key is ignored silently, so every key here was proven by count."""
    return {"result_index": int(result_index), "with_boundaries": False,
            "filters": {"type_single_family": True, K_TXN: [txn], "extra_last_sale_value_min": 1000,
                        "extra_is_last_sale_interfamily": False, "extra_last_sale_date_min": since},
            "addresses": [county_address(fips, name, state)], "polygon": world()}


def allocate(sample: int, counts: dict) -> dict:
    """The sample spread over the types by their share (largest remainder), never more than a type holds."""
    total = sum(max(0, int(v)) for v in counts.values())
    if total <= 0 or sample <= 0:
        return {k: 0 for k in counts}
    want = min(sample, total)
    raw = {k: want * max(0, int(v)) / float(total) for k, v in counts.items()}
    out = {k: min(int(raw[k]), int(counts[k])) for k in counts}
    left = want - sum(out.values())
    for k in sorted(counts, key=lambda k: -(raw[k] - int(raw[k]))):
        if left <= 0:
            break
        if out[k] < int(counts[k]):
            out[k] += 1
            left -= 1
    return out


def split_address(text: str) -> dict:
    """'100 Example St, Sampleton, TN 37999' -> street, city, state, zip."""
    parts = [p.strip() for p in str(text or "").split(",") if p.strip()]
    out = {"street": parts[0] if parts else "", "city": "", "state": "", "zip": ""}
    if len(parts) >= 3:
        out["city"] = parts[1]
    tail = parts[-1].split() if len(parts) >= 2 else []
    for t in tail:
        if len(t) == 2 and t.isalpha():
            out["state"] = t.upper()
        elif t[:5].isdigit():
            out["zip"] = t[:5]
    if len(parts) == 2 and not out["state"]:
        out["city"] = parts[1]
    return out


# ---------------------------------------------------------------------- the deeds
def slim(detail: dict) -> dict:
    """What the sizing reads from a SiftMap detail, kept small for the 30-day cache."""
    d = detail or {}
    return {"sale_history": [{"sale_date": s.get("sale_date"), "sale_price": s.get("sale_price"),
                              "buyer_name": s.get("buyer_name") or "", "seller_name": s.get("seller_name") or ""}
                             for s in d.get("sale_history") or [] if isinstance(s, dict)],
            "mls_history": [{"status_date": m.get("status_date"), "status": m.get("status") or "", "price": m.get("price")}
                            for m in d.get("mls_history") or [] if isinstance(m, dict)],
            "years_built": d.get("years_built"), "value": d.get("total_market_value")}


def failed_listing(mls: list, sold: date | None) -> bool:
    if not sold:
        return False
    for m in mls or []:
        st = str(m.get("status") or "").strip().lower()
        when = _day(m.get("status_date"))
        if when and any(w in st for w in FAILED_MLS) and timedelta(0) < (sold - when) <= timedelta(days=sellerseed.LISTED_DAYS):
            return True
    return False


def sale_from(row: dict, d: dict, txn: str) -> tuple[dict | None, str]:
    """(the homeowner's sale to the investor, '') or (None, why it cannot be read)."""
    sh = [s for s in d.get("sale_history") or [] if _day(s.get("sale_date"))]
    sh.sort(key=lambda s: _day(s.get("sale_date")), reverse=True)
    idx = 1 if txn in EXIT_TYPES else 0
    if len(sh) <= idx:
        return None, "the deed history is too short to show who sold"
    buy = sh[idx]
    sold = _day(buy.get("sale_date"))
    built = sellerseed._num(d.get("years_built"))
    if txn in EXIT_TYPES and built and sold and int(built) >= sold.year:
        return None, "new construction (the earlier deed sold land, not a house)"
    prev = next((s for s in sh[idx + 1:] if _day(s.get("sale_date"))), None)
    if txn in EXIT_TYPES and sellerseed._num(sh[0].get("sale_price")) > 0:
        value = sellerseed._num(sh[0].get("sale_price"))      # the resale: a price on a deed, not an estimate
    else:
        value = sellerseed._num(row.get("estimatedValue")) or sellerseed._num(d.get("value"))
    return {"id": str(row.get("id") or ""), "txn": txn, "address": row.get("address") or "",
            "record": row.get("saved_uuid") or "", "seller_name": str(buy.get("seller_name") or "").strip(),
            "buyer_name": str(buy.get("buyer_name") or "").strip(), "sale_date": sold.isoformat() if sold else "",
            "price": sellerseed._num(buy.get("sale_price")), "value": value,
            "prev_sale_date": (_day(prev.get("sale_date")).isoformat() if prev else ""),
            "mls_failed": failed_listing(d.get("mls_history") or [], sold)}, ""


def deeds_path(fips: str) -> Path:
    return Path(config.RUNS_DIR) / "seller_seed" / ("deeds_%s.json" % fips)


def sweep(sm, fips: str, cname: str, state: str, since: str, sample: int, month: str) -> dict:
    """Counts per type and the rows picked for the sample (spread by share, a stable pick within each type)."""
    counts, pools, searches = {}, {}, 0
    for txn in TYPES:
        r = sm.search(search_body(fips, cname, state, txn, since, 1))
        searches += 1
        counts[txn] = int(r.get("total_results") or 0)
        pools[txn] = [x for x in r.get("data") or [] if isinstance(x, dict) and x.get("id")]
    slots = allocate(sample, counts)
    picks = []
    for txn in TYPES:
        if not slots.get(txn):
            continue
        pool = pools[txn]
        if counts[txn] > len(pool) and slots[txn] < counts[txn]:
            # The first page is whatever order SiftMap keeps; a second page from a stable place in the type spreads
            # the sample over it (the offset changes each month, so a new month reads new houses).
            offset = 1 + _stable("%s|%s|%s" % (fips, txn, month)) % max(1, counts[txn] - PAGE + 1)
            if offset > 1:
                r = sm.search(search_body(fips, cname, state, txn, since, offset))
                searches += 1
                more = [x for x in r.get("data") or [] if isinstance(x, dict) and x.get("id")]
                have = {str(x["id"]) for x in pool}
                pool = pool + [x for x in more if str(x["id"]) not in have]
        pool = sorted(pool, key=lambda x: _stable("%s|%s" % (month, x["id"])))
        picks += [(txn, x) for x in pool[:slots[txn]]]
    return {"counts": counts, "slots": slots, "picks": picks, "searches": searches}


def read_deeds(sm, fips: str, picks: list, today: date) -> dict:
    cache = _load(deeds_path(fips), {})
    cut = (today - timedelta(days=DEED_DAYS)).isoformat()
    left = qs.deed_reads_left()
    sales, skipped = [], Counter()
    new = cached = errors = unread = 0
    for txn, row in picks:
        rid = str(row.get("id"))
        hit = cache.get(rid)
        if isinstance(hit, dict) and str(hit.get("at") or "") >= cut:
            d = hit.get("d") or {}
            cached += 1
        else:
            if new >= left:
                unread += 1
                continue
            try:
                d = slim(sm.get_detail(rid))
            except Exception:  # noqa: BLE001  (one unreadable deed is one less in the sample)
                errors += 1
                continue
            new += 1
            cache[rid] = {"at": today.isoformat(), "d": d}
        sale, why = sale_from(row, d, txn)
        if sale is None:
            skipped[why] += 1
            continue
        sales.append(sale)
    if new:
        qs.count_reads(new)
        _save(deeds_path(fips), {k: v for k, v in cache.items() if str((v or {}).get("at") or "") >= cut})
    # how many of the sampled sales name the same seller: two or more is a seller shedding houses
    key = lambda s: " ".join(sellerseed.tokens(s.get("seller_name") or ""))  # noqa: E731
    seen = Counter(key(s) for s in sales if key(s))
    for s in sales:
        s["owner_count"] = seen.get(key(s), 0) if key(s) else 0
        s["seller_type"] = sellerseed.classify_seller(s.get("seller_name") or "")
    return {"sales": sales, "skipped": dict(skipped), "new": new, "cached": cached, "errors": errors, "unread": unread,
            "left": max(0, left - new)}


# ---------------------------------------------------------------------- the trace (paid, opt-in)
ORG_TYPES = ("company", "bank", "government", "trustee")


def named_org(sale: dict) -> str:
    """The seller's name for the sample file, only when it is an organization (so the typing can be checked).
    A person, co-owners, an estate (it names someone who died) or a family trust is never named in a file."""
    return str(sale.get("seller_name") or "") if sale.get("seller_type") in ORG_TYPES else ""


def people_of(sales: list) -> list[dict]:
    out, seen = [], set()
    for s in sales:
        if s.get("seller_type") not in sellerseed.PEOPLE_TYPES:   # an estate's people would reveal a death
            continue
        place = split_address(s.get("address"))
        for first, last in sellerseed.named_people(s.get("seller_name") or ""):
            k = (first.lower(), last.lower())
            if k in seen:
                continue
            seen.add(k)
            out.append({"first": first, "last": last, "sale": s.get("id"), "street": place["street"],
                        "city": place["city"], "state": place["state"], "zip": place["zip"]})
    return out


def quote(n_people: int) -> float:
    per_pair = float(qs.setting("AGENTS_REAL_CONTACT_USD", 0.03))
    return round(n_people * (SMARTSKIP_HIT + PHONES_PER_PERSON * per_pair), 2)


def _skip():
    if SKIP is not None:
        return SKIP
    from ..autopilot.sources import SmartSkip

    class SeedSkip(SmartSkip):
        """The autopilot's SmartSkip client and order book, under its own label: an order the seller seed paid
        for is collected by the seller seed, never by the retrace."""
        TRACE_LABEL = "seller_seed"

    return SeedSkip()


def _real_contact(key: str, name: str, phone: str, state: str) -> dict:
    if REAL_CONTACT is not None:
        return REAL_CONTACT(key, name, phone, state)
    import deal_buyer_dp
    return deal_buyer_dp._real_contact(key, name, phone, state)


def _seed_spent(day: str) -> float:
    try:
        return float(store.kv_get("inbound:seed:usd:%s" % day) or 0)
    except ValueError:
        return 0.0


def _seed_book(day: str, usd: float) -> None:
    if usd > 0:
        store.kv_set("inbound:seed:usd:%s" % day, "%.4f" % (_seed_spent(day) + usd))


def trace(task: dict, people: list, market: str, county_label: str, months: int, max_usd: float, today: date) -> dict:
    """Trace, verify, hash and stage. Every outcome is a result that says what happened; nothing raises."""
    out = {"asked": True, "people": len(people), "quote": quote(len(people)), "live": config.task_live(task)}
    if not people:
        out["note"] = "none of the sampled sellers is a person the deed names, so there is nobody to trace"
        return out
    if not out["live"]:
        out["dry"] = True
        out["note"] = ("this box is dry, so nothing was bought: a live run traces the %d people for up to $%.2f, keeps "
                       "only the numbers Trestle matches to the person's name, hashes them and stages the Meta audience "
                       "upload for a person to release" % (len(people), out["quote"]))
        return out
    folder = sellerseed.seed_dir(market)
    traced = _load(folder / "traced.json", {})
    verified = _load(folder / "verify.json", {})
    cut = (today - timedelta(days=TRACE_DAYS)).isoformat()
    todo = [p for p in people if str((traced.get("%s|%s" % (p["first"].lower(), p["last"].lower())) or {}).get("at") or "") < cut]
    cost = quote(len(todo))
    out["reused"] = len(people) - len(todo)
    out["quote"] = cost
    if cost > max_usd:
        out["note"] = ("the quote of $%.2f is over max_usd $%.2f, so nothing was bought (ask with a higher max_usd or a "
                       "smaller sample)" % (cost, max_usd))
        return out
    budget = qs.Budget(int(task.get("id") or 0), max_usd)
    seed_cap = float(qs.setting("INBOUND_SEED_DAILY_USD", 50.0))
    if todo and not budget.allows(cost, "the seller seed trace"):
        out["note"] = budget.skipped[-1]
        return out
    if todo and _seed_spent(today.isoformat()) + cost > seed_cap:
        out["note"] = ("the seller seed's own day cap ($%.0f, INBOUND_SEED_DAILY_USD) would be passed, so nothing was "
                       "bought today" % seed_cap)
        return out
    skip = _skip()
    key = (os.environ.get("TRESTLE_PAID_API_KEY") or os.environ.get("TRESTLE_API_KEY") or "").strip()
    if todo and not skip.configured():
        out["note"] = "SmartSkip is not set up on this box (SMARTSKIP_EMAIL and SMARTSKIP_PASSWORD)"
        return out
    if todo and not key and REAL_CONTACT is None:
        out["note"] = "Trestle is not set up on this box (TRESTLE_PAID_API_KEY or TRESTLE_API_KEY)"
        return out
    spent = 0.0
    if todo:
        from ..autopilot.sources import Subject
        subjects, by_uuid = [], {}
        for i, p in enumerate(todo):
            u = "seed-%s-%d" % (p.get("sale") or "x", i)
            by_uuid[u] = p
            subjects.append(Subject(record_uuid=u, owner_uuid="", kind="person", first=p["first"], last=p["last"],
                                    street=p["street"], city=p["city"], state=p["state"], zip=p["zip"]))
        try:
            found, billed = skip.trace(subjects)
        except Exception as exc:  # noqa: BLE001  (a paid order stays in the book; the next ask collects it)
            out["note"] = "SmartSkip did not finish (%s); a paid order is kept and the next ask collects it" % str(exc)[:200]
            return out
        if billed:
            budget.charge(billed, "seller seed: SmartSkip")
            _seed_book(today.isoformat(), billed)
            spent += billed
        details = getattr(skip, "details", {}) or {}
        for u, p in by_uuid.items():
            got = details.get(u) or {}
            traced["%s|%s" % (p["first"].lower(), p["last"].lower())] = {
                "at": today.isoformat(), "numbers": [n["number"] for n in found.get(u) or []],
                "city": got.get("mailing_city") or "", "state": got.get("mailing_state") or "",
                "zip": got.get("mailing_zip") or "", "deceased": bool(got.get("deceased"))}
        _save(folder / "traced.json", traced)
    per_pair = float(qs.setting("AGENTS_REAL_CONTACT_USD", 0.03))
    rows, matched, checks, dead = [], 0, 0, 0
    for p in people:
        t = traced.get("%s|%s" % (p["first"].lower(), p["last"].lower())) or {}
        if t.get("deceased"):
            dead += 1                              # SmartSkip says this person died: never in an audience
            continue
        kept = []
        for n in (t.get("numbers") or [])[:VERIFY_MAX]:
            vk = "%s %s|%s" % (p["first"], p["last"], n)
            v = verified.get(vk)
            if v is None:
                if spent + per_pair > max_usd:
                    break
                res = _real_contact(key, "%s %s" % (p["first"], p["last"]), n, "")
                checks += 1
                spent += per_pair
                lit = ((res.get("add_ons") or {}).get("litigator_checks") or {}).get("phone.is_litigator_risk")
                m = res.get("phone.name_match")
                v = {"match": m is True or str(m).lower() == "true", "litigator": bool(lit), "error": res.get("error") or "",
                     "at": today.isoformat()}
                if not v["error"]:
                    verified[vk] = v
            if v.get("match") and not v.get("litigator"):
                kept.append(n)
        if not kept:
            continue
        matched += 1
        place = {"city": t.get("city") or p["city"], "state": t.get("state") or p["state"], "zip": t.get("zip") or p["zip"]}
        for n in kept:
            rows.append(sellerseed.meta_row({"phone": n, "first": p["first"], "last": p["last"], **place}))
    if checks:
        usd = round(checks * per_pair, 2)
        budget.charge(usd, "seller seed: Trestle Real Contact (%d checks)" % checks)
        _seed_book(today.isoformat(), usd)
    _save(folder / "verify.json", verified)
    out.update(spent=round(spent, 2), checks=checks, matched=matched, deceased=dead)
    if not rows:
        out["note"] = "no number came back matched to its person's name, so nothing was staged"
        return out
    path = folder / ("meta_seed_%s_%s.csv" % (sellerseed.market_slug(market), today.isoformat()))
    wrote = sellerseed.write_meta_file(rows, path)
    from ..autopilot import inbound_audience as ia
    item = {"key": "seed:%s" % sellerseed.market_slug(market), "audience": "seller_seed",
            "name": "SiftStack sold-to-investor sellers %s" % county_label,
            "description": "People who sold a house to an investor in %s in the last %d months, skip traced and "
                           "confirmed by name, hashed, %s" % (county_label, months, today.isoformat()),
            "file": str(path), "rows": wrote, "people": matched, "sha256": sellerseed.file_sha256(path),
            "schema": list(sellerseed.META_SCHEMA), "customer_file_source": "PARTNER_PROVIDED_ONLY",
            "account": ia.account_of(_profile()), "market": county_label, "created": _now().isoformat(timespec="seconds")}
    bid, said = ia.stage_audience(item, STAGE_ID)
    out.update(batch=bid, rows=wrote, staged=said, file=path.name)
    return out


# ---------------------------------------------------------------------- the workflow
def run(task: dict) -> dict:
    inputs, details = qs.inputs_of(task)
    p = _profile()
    text = str(inputs.get("county") or "").strip() or default_county(p)
    months = _int_in(inputs.get("months"), 24, 1, 60)
    sample = _int_in(inputs.get("sample"), 150, 10, 300)
    want_trace = _yes(inputs.get("trace"))
    try:
        max_usd = float(str(inputs.get("max_usd") or "50").replace("$", "").strip())
    except ValueError:
        max_usd = 50.0
    files = qs.files_dir(task, NAME)
    base = {"run_dir": str(files.parent), "months": months, "sample_target": sample}
    if not text:
        return dict(base, ok=False, problem="no county was given and the inbound profile names none "
                                            "(service_area.counties); ask with a county, for example Knox, TN")
    found = county_of(text)
    if not found:
        return dict(base, ok=False, problem="could not find the county %r; give it as a name and state (Knox, TN) or "
                                            "a five-digit FIPS code" % text)
    fips, cname, state = found
    label = "%s County, %s" % (cname, state)
    market = "%s, %s" % (cname, state)
    try:
        sm = SIFTMAP if SIFTMAP is not None else qs.siftmap()
    except qs.MissingKey as exc:
        return dict(base, ok=False, problem=str(exc))
    now = _now()
    today = now.date()
    since = (today - timedelta(days=int(round(months * 30.44)))).isoformat()
    try:
        sw = sweep(sm, fips, cname, state, since, sample, today.strftime("%Y-%m"))
    except Exception as exc:  # noqa: BLE001
        return dict(base, ok=False, county=label, problem="SiftMap refused the search (%s)" % str(exc)[:200])
    total = sum(sw["counts"].values())
    if not total:
        return dict(base, ok=False, county=label, counts=sw["counts"], searches=sw["searches"],
                    problem="SiftMap shows no investor purchases in %s in the last %d months" % (label, months))
    rd = read_deeds(sm, fips, sw["picks"], today)
    if not rd["sales"]:
        why = ("the day's SiftMap reads are used up (AGENTS_DEAL_READS_PER_DAY); ask again tomorrow" if rd["unread"]
               else "no sampled deed could be read")
        return dict(base, ok=False, county=label, counts=sw["counts"], searches=sw["searches"], reads=rd["new"],
                    problem=why)
    sizing = sellerseed.sizing(rd["sales"], county=label, as_of=today, market=market)
    sizing["months"], sizing["investor_purchases"] = months, total
    saved = sellerseed.save_sizing(sizing, market)
    order = launch_order(sizing)
    slug = sellerseed.market_slug(market)
    js = "seller_seed_%s_%s.json" % (slug, today.isoformat())
    (files / js).write_text(json.dumps({"sizing": sizing, "counts": sw["counts"], "slots": sw["slots"],
                                        "skipped": rd["skipped"], "order": order}, indent=1),
                            encoding="utf-8", newline="\n")
    cs = "sampled_sales_%s_%s.csv" % (slug, today.isoformat())
    with (files / cs).open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["type", "sale_date", "price", "value", "seller_name", "seller_type", "avatars", "owned_years",
                    "failed_listing", "house", "datasift_link"])
        for s in rd["sales"]:
            link = ""
            if s.get("record"):
                try:
                    from datasift_links import record_url
                    link = record_url(s["record"])
                except Exception:  # noqa: BLE001
                    link = ""
            w.writerow([s["txn"], s["sale_date"], int(s["price"] or 0), int(s["value"] or 0), named_org(s),
                        s["seller_type"], " ".join(sellerseed.avatar_signals(s)), sellerseed.tenure_years(s) or "",
                        "yes" if s["mls_failed"] else "", s["address"], link])
    people = people_of(rd["sales"])
    if want_trace:
        tr = trace(task, people, market, label, months, max_usd, today)
    else:
        tr = {"asked": False, "people": len(people), "quote": quote(len(people))}
    return dict(base, ok=True, county=label, market=market, since=since, counts=sw["counts"], total=total,
                searches=sw["searches"], sampled=len(sw["picks"]), read_new=rd["new"], read_cached=rd["cached"],
                read_errors=rd["errors"], not_read=rd["unread"], reads_left=rd["left"], skipped=rd["skipped"],
                sizing=sizing, saved=saved, order=order, files=[js, cs], trace=tr, live=config.task_live(task),
                example=profile_mod.is_example(p) if p else False)


def _pct(v: float) -> str:
    return "%d%%" % int(round(float(v or 0) * 100))


def render(task: dict, r: dict) -> str:
    if not r.get("ok"):
        return qs.safe_text("No seller seed: %s." % (r.get("problem") or "no reason given"))
    nm = names()
    counts = r.get("counts") or {}
    mix = ", ".join("%s %s" % (k, format(int(v), ",")) for k, v in sorted(counts.items(), key=lambda kv: -kv[1]) if v)
    lines = ["Seller seed for %s, last %d months: %s investor purchases on SiftMap (%s); %d deeds read (%d new, %d "
             "kept from the last %d days)." % (r["county"], r["months"], format(int(r["total"]), ","), mix,
                                              r["read_new"] + r["read_cached"], r["read_new"], r["read_cached"], DEED_DAYS)]
    s = r.get("sizing") or {}
    shares = s.get("shares") or {}
    parts = ["%s %s (%s)" % (_pct(v), nm.get(k, k), sellerseed.SIGNAL_WORDS.get(k, ""))
             for k, v in sorted(shares.items(), key=lambda kv: -kv[1])]
    lines.append("Of %d investor purchases with a readable homeowner seller: %s. A sale can show more than one."
                 % (int(s.get("readable") or 0), "; ".join(parts) or "no sign on any deed"))
    ex = s.get("excluded") or {}
    if ex:
        lines.append("Left out: %s." % "; ".join("%d %s" % (int(v.get("count") or 0), v.get("why") or k)
                                                 for k, v in ex.items()))
    if r.get("skipped"):
        lines.append("Not counted: %s." % "; ".join("%d %s" % (n, why) for why, n in r["skipped"].items()))
    order = [nm.get(a, a) for a in r.get("order") or []]
    if order:
        lines.append("Launch order for the micro setups and ad groups: %s. Not measurable from a deed: %s." % (
            ", ".join(order), " and ".join(nm.get(a, a) for a in sellerseed.NOT_MEASURED)))
    if r.get("not_read"):
        lines.append("%d sampled deeds were not read: the day's SiftMap reads ran out (ask again tomorrow and the "
                     "rest are read)." % r["not_read"])
    shown = [qs.file_line(task, label, name) for label, name in zip(("Sizing", "Sampled sales"), r.get("files") or [])]
    lines += shown
    tr = r.get("trace") or {}
    if not tr.get("asked"):
        if tr.get("people"):
            lines.append("A Meta audience of these sellers: %d people the deeds name; tracing them would cost up to "
                         "$%.2f (ask with trace yes on a live box)." % (tr["people"], tr["quote"]))
    else:
        if tr.get("batch") and tr.get("staged", "").startswith("staged"):
            lines.append("Traced %d people for $%.2f: %d matched by name, %d rows in the hashed file, %s for a person to "
                         "release (`release batch %d`)." % (tr["people"] - tr.get("reused", 0), tr.get("spent", 0.0),
                                                            tr.get("matched", 0), tr.get("rows", 0), tr["staged"],
                                                            tr["batch"]))
        elif tr.get("batch"):
            lines.append("The same hashed file is %s." % tr.get("staged"))
        else:
            lines.append("Trace: %s." % (tr.get("note") or "nothing was staged"))
    lines.append(RULES_LINE)
    if r.get("example"):
        lines.append("This used the invented example profile; set up the real one before uploading anything.")
    return qs.safe_text("\n".join(lines))
