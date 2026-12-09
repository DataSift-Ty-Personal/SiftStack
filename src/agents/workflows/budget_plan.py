"""budget_plan: a monthly inbound budget split across Google search, Meta, local SEO and content (Nova's workflow).

It works from the break-even cost per lead, never from a guess:

    break-even cost per lead      = average fee x lead-to-contract rate x contract-to-close rate
    break-even cost per contract  = average fee x contract-to-close rate

The fee comes from the profile (ads.average_fee). The two rates come from the install's own numbers once
the last 180 days carry them (20 leads for lead to contract, 2 contracts for contract to close, the same
floors roi.py judges on); before that from the profile (ads.lead_to_contract, ads.contract_to_close); and
only then from the paid ads research's worked example (2% and 70%), said as assumed every time. Beside it,
the break-even per qualified lead and per appointment: the fee times the share of each stage that closes
(the profile's ads.stage_close_rates, else the default close rates).

The split starts from a stated starting split (Google search first: sellers type what they want) and moves
toward a channel whose measured cost per contract sits well under break-even and away from one well over
it. Meta is then funded in whole micro setups: one ad set at $50 a day (metaspec.micro_daily, the profile's
ads.meta_micro_daily), $1,520 a month. Meta's weighted dollars over that unit, rounded, is the number of
setups; none at all becomes one once the budget reaches ads.meta_min_total ($5,000) and the measured numbers
did not halve Meta; the owner's own meta_setups wins over both. The difference moves to or from Google
search, and a plan that pushes Google under ads.google_min ($2,000) says so and keeps the owner's numbers.
The setups are named by the seller avatars they start on (a seller seed ranks them for the market).

Then what to expect: clicks, leads, qualified leads, appointments and contracts a month per channel and in
total, as planning ranges for a market this size (inbound/benchmarks.py), replaced channel by channel by the
install's own numbers once a channel has 20 leads behind it. Read only.
"""
from __future__ import annotations

import math
import re
from datetime import datetime

from .. import config, slack, store

CRM = None              # the selftest injects a fake; otherwise the budgeted Open API key client
NOW = None              # the selftest pins the clock; otherwise the 180 days end now
NAME = "budget_plan"
# (bucket, how it is said, starting share, why). A starting split, not a measurement.
START = (("google_search", "Google search ads", 0.55, "sellers type what they want; the main paid play"),
         ("local_seo", "Local SEO (Business Profile, reviews, listings, the site)", 0.20,
          "the base every channel lands on, and map pack clicks cost nothing"),
         ("meta", "Meta ads (Housing category)", 0.15, "reaches sellers who are not searching yet"),
         ("content", "Content and video", 0.10, "videos and pages that answer what sellers search"))
MEASURED = {"google_search": ("google_ads",), "meta": ("meta",)}
DAYS_A_MONTH = 30.4
MICRO_DAILY = 50.0          # one micro setup, when neither metaspec nor the profile says otherwise
META_MIN_TOTAL = 5000.0     # the budget at which Meta gets its first setup even when its share rounds to none
GOOGLE_MIN = 2000.0         # under this a month of search buys too few clicks to learn from
ASSUMED_L2C, ASSUMED_C2C = 0.02, 0.70      # the paid ads research's worked example: $15,000 x 2% x 70%
# The share of each stage that goes on to close, when neither the profile nor the bidding module says.
CLOSE_RATES = {"qualified": 0.06, "appointment": 0.18, "offer": 0.30, "contract": 0.75}
_LOAD = object()            # make_plan's sizing default: read the seller seed from disk only when needed
_WORDS = {"zero": 0, "none": 0, "no": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
          "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}


def _folder(task: dict):
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _money(v) -> str:
    return "$" + "{:,.0f}".format(float(v or 0))


def _n(count: int, word: str) -> str:
    return "%d %s%s" % (count, word, "" if count == 1 else "s")


def dollars(text) -> float:
    """$3,000 / 3000 / 3k / 2.5k as dollars; 0 when it is not a number."""
    t = str(text or "").strip().lower().replace(",", "").replace("$", "")
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(k|thousand)?$", t)
    if not m:
        return 0.0
    return float(m.group(1)) * (1000 if m.group(2) else 1)


def setups(text) -> int | None:
    """The owner's number of Meta micro setups: "2", "two", "none" (0); None when not given or unreadable."""
    t = str(text if text is not None else "").strip().lower()
    if not t:
        return None
    m = re.match(r"^(\d{1,2})\b", t)
    if m:
        return int(m.group(1))
    first = t.split()[0]
    return _WORDS.get(first)


def _rate(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if x > 1:
        x = x / 100.0               # "2" or "70" in a profile means percent
    return x if 0 < x <= 1 else None


def _pos(v, default: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return x if x > 0 else default


def rates(ads: dict, roll: dict) -> dict:
    """The fee and the two rates, each with where it came from: measured, profile or assumed."""
    from inbound import roi
    t = (roll or {}).get("total") or {}
    try:
        fee = float((ads or {}).get("average_fee") or 0) or None
    except (TypeError, ValueError):
        fee = None
    if (t.get("leads") or 0) >= roi.MIN_LEADS:
        l2c, l2c_src = (t.get("contract") or 0) / float(t["leads"]), "measured over %d leads" % t["leads"]
    elif _rate((ads or {}).get("lead_to_contract")):
        l2c, l2c_src = _rate(ads["lead_to_contract"]), "from the profile"
    else:
        l2c, l2c_src = ASSUMED_L2C, "assumed"
    # A deal closes weeks after its contract, so contract to close is measured only once one has closed.
    if (t.get("contract") or 0) >= roi.MIN_CONTRACTS and (t.get("closed") or 0) >= 1:
        c2c, c2c_src = (t.get("closed") or 0) / float(t["contract"]), "measured over %d contracts" % t["contract"]
    elif _rate((ads or {}).get("contract_to_close")):
        c2c, c2c_src = _rate(ads["contract_to_close"]), "from the profile"
    else:
        c2c, c2c_src = ASSUMED_C2C, "assumed"
    return {"fee": fee, "l2c": l2c, "l2c_from": l2c_src, "c2c": c2c, "c2c_from": c2c_src,
            "cpl": round(fee * l2c * c2c, 2) if fee and c2c else None,
            "cpc": round(fee * c2c, 2) if fee and c2c else None}


def stage_rates(ads: dict) -> tuple[dict, str]:
    """(the share of each stage that closes, where it came from): the profile's ads.stage_close_rates, else
    the bidding module's CLOSE_RATES, else this module's defaults."""
    have = (ads or {}).get("stage_close_rates")
    if isinstance(have, dict):
        got = {k: _rate(have.get(k)) for k in CLOSE_RATES}
        if any(got.values()):
            return {k: (v if v else CLOSE_RATES[k]) for k, v in got.items()}, "from the profile"
    try:
        from inbound import bidding
        base = {k: float(v) for k, v in dict(bidding.CLOSE_RATES).items() if k in CLOSE_RATES}
        if base:
            return dict(CLOSE_RATES, **base), "the default close rates"
    except Exception:  # noqa: BLE001  (no bidding module yet: the same defaults stand)
        pass
    return dict(CLOSE_RATES), "the default close rates"


def micro_daily(profile: dict | None) -> float:
    """One micro setup's daily budget: metaspec.micro_daily(profile), else the profile's ads.meta_micro_daily,
    else metaspec.MICRO_DAILY, else $50."""
    try:
        from inbound import metaspec
    except Exception:  # noqa: BLE001  (metaspec mid-edit or absent: the profile and the default stand)
        metaspec = None
    fn = getattr(metaspec, "micro_daily", None)
    if callable(fn):
        try:
            v = float(fn(profile or {}))
            if v > 0:
                return v
        except Exception:  # noqa: BLE001
            pass
    v = _pos(((profile or {}).get("ads") or {}).get("meta_micro_daily"), 0.0)
    if v > 0:
        return v
    return _pos(getattr(metaspec, "MICRO_DAILY", None), MICRO_DAILY)


def _half_up(x: float) -> int:
    return int(math.floor(x + 0.5))


def _launch(n: int, sizing) -> dict:
    """The avatars n micro setups start on, in the launch order; with 3 or more one setup is the control (the
    core message with no callout), as the Meta plan builds it."""
    if n <= 0:
        return {"ids": [], "names": [], "note": "", "control": False}
    from ..autopilot import inbound_nova as nova
    if sizing is _LOAD:
        sizing = nova.load_sizing()
    order = nova.ranked_avatars(sizing)
    names = nova.avatar_names()
    take = n - 1 if n >= 3 else n
    ids = order[:take]
    return {"ids": ids, "names": [names.get(a, a) for a in ids], "note": nova.sizing_note(sizing), "control": n >= 3}


def _absorb(split: dict, need: float) -> list[tuple[str, float]]:
    """Take `need` dollars for Meta out of Google search, then content, then local SEO; (bucket, dollars) moved."""
    moved = []
    for k in ("google_search", "content", "local_seo"):
        if need <= 0:
            break
        take = min(split[k], need)
        if take > 0:
            split[k] -= take
            need -= take
            moved.append((k, take))
    return moved


def make_plan(budget: float, ads: dict, roll: dict, *, meta_setups: int | None = None, profile: dict | None = None,
              sizing=_LOAD) -> dict:
    """The month's split, the break-even figures, Meta in whole micro setups, what to expect, and a reason for
    every dollar. sizing: a seller seed sizing dict, None for the default order, or left out to read the
    newest one from disk when Meta gets a setup."""
    from inbound import benchmarks, roi
    prof = profile if profile is not None else {"ads": ads or {}}
    ads = ads or (prof.get("ads") or {})
    r = rates(ads, roll)
    weights = {k: w for k, _label, w, _why in START}
    reasons = {k: why for k, _label, _w, why in START}
    labels = {k: label for k, label, _w, _why in START}
    judged, halved = {}, set()
    chans = (roll or {}).get("channels") or {}
    for bucket, keys in MEASURED.items():
        rows = [chans[k] for k in keys if k in chans]
        spend = sum(float(x.get("spend") or 0) for x in rows)
        if not rows or spend <= 0:
            continue
        leads = sum(int(x.get("leads") or 0) for x in rows)
        contracts = sum(int(x.get("contract") or 0) for x in rows)
        if leads < roi.MIN_LEADS and contracts < roi.MIN_CONTRACTS:
            judged[bucket] = "%s spent for %d leads and %d contracts: too few to judge (needs %d leads or %d contracts)" % (
                _money(spend), leads, contracts, roi.MIN_LEADS, roi.MIN_CONTRACTS)
            continue
        cpc = spend / contracts if contracts else None
        if cpc and r["cpc"]:
            ratio = cpc / r["cpc"]
            if ratio <= 0.8:
                weights[bucket] *= 1.25
                judged[bucket] = "%s a contract against %s break-even: room to add" % (_money(cpc), _money(r["cpc"]))
            elif ratio >= 1.3:
                weights[bucket] *= 0.5
                halved.add(bucket)
                judged[bucket] = "%s a contract against %s break-even: cut or fix before adding a dollar" % (
                    _money(cpc), _money(r["cpc"]))
            else:
                judged[bucket] = "%s a contract, near the %s break-even: hold" % (_money(cpc), _money(r["cpc"]))
        elif not contracts:
            weights[bucket] *= 0.5
            halved.add(bucket)
            judged[bucket] = "%d leads and no contract for %s: fix lead quality and follow-up first" % (leads, _money(spend))
        else:
            judged[bucket] = "%s a contract (no fee in the profile to judge it against)" % _money(cpc)
    total_w = sum(weights.values()) or 1.0
    split = {k: budget * w / total_w for k, w in weights.items()}

    # Meta in whole micro setups.
    daily = micro_daily(prof)
    unit = round(daily * DAYS_A_MONTH, 2)
    weighted = split["meta"]
    min_total = _pos(ads.get("meta_min_total"), META_MIN_TOTAL)
    google_min = _pos(ads.get("google_min"), GOOGLE_MIN)
    n = _half_up(weighted / unit) if unit > 0 else 0
    why_n = "rounded from Meta's share"
    if n == 0 and budget >= min_total and "meta" not in halved:
        n, why_n = 1, "the first setup, since the budget reaches %s" % _money(min_total)
    owner = meta_setups is not None and meta_setups >= 0
    notes = []
    if owner:
        n, why_n = int(meta_setups), "your number"
    asked = None
    if unit > 0 and n * unit > budget:
        asked, n = n, int(budget // unit)
        why_n = "the most the budget holds"
    meta = round(n * unit, 2)
    moved = 0.0
    shifts: list[tuple[str, float]] = []
    if meta < weighted:
        split["google_search"] += weighted - meta
        if n == 0:
            moved = weighted
    elif meta > weighted:
        shifts = _absorb(split, meta - weighted)
    split["meta"] = meta
    if n == 0 and asked:
        notes.append("Meta: one micro setup costs %s a month, more than the whole %s budget, so Meta gets none and "
                     "its share goes to Google search" % (_money(unit), _money(budget)))
    elif n == 0 and owner:
        notes.append("Meta: none, by your number (meta_setups 0); its share goes to Google search")
    elif n == 0 and weighted > 0 and "meta" in halved and budget >= min_total:
        notes.append("Meta: its own numbers halved its share to %s, under one micro setup (%s a month), so it goes to "
                     "Google search until they improve; set meta_setups to run a setup anyway" % (
                         _money(weighted), _money(unit)))
    elif n == 0 and weighted > 0:
        notes.append("Meta: %s a month is under one micro setup (one ad set at %s a day, %s a month), so it goes to "
                     "Google search; Meta starts at %s a month (ads.meta_min_total), or set meta_setups to start it now" % (
                         _money(weighted), _money(daily), _money(unit), _money(min_total)))
    launch = _launch(n, sizing)

    rounded = {k: round(v / 10.0) * 10 for k, v in split.items() if k != "meta"}
    rounded["meta"] = round(meta)
    rounded["google_search"] += round(budget - sum(rounded.values()))
    if n > 0:
        starts = list(launch["names"]) + (["a control ad with no callout"] if launch["control"] else [])
        said = ", ".join(starts[:-1]) + " and " + starts[-1] if len(starts) > 1 else (starts[0] if starts else "")
        whose = ((", the most a %s budget holds (you asked for %d)" % (_money(budget), asked)) if asked else
                 " by your number" if owner else "")
        line = "Meta: %s at %s a day (%s a month)%s, starting on %s (%s)" % (
            _n(n, "micro setup"), _money(daily), _money(meta), whose, said, launch["note"])
        diff = meta - weighted
        if abs(diff) >= 10 and not owner:
            line += "; Meta's share was %s, so the %s %s Google search" % (
                _money(weighted), _money(abs(diff)), "comes from" if diff > 0 else "goes to")
        notes.insert(0, line)
        if shifts and any(k != "google_search" for k, _x in shifts):
            short = {"content": "content and video", "local_seo": "local SEO"}
            notes.append("Google search could not cover Meta alone, so %s came from %s" % (
                _money(sum(x for k, x in shifts if k != "google_search")),
                " and ".join(short[k] for k, _x in shifts if k != "google_search")))
        if rounded["google_search"] < google_min:
            notes.append("Google search at %s is under the %s a month the profile sets as its floor (ads.google_min): "
                         "search is where a seller ready right now shows up, and a month that small buys too few clicks "
                         "to learn from; raise the budget or lower meta_setups (the numbers above are kept as they are)" % (
                             _money(rounded["google_search"]), _money(google_min)))
    rows = [{"bucket": labels[k], "monthly": rounded[k], "share_pct": round(100.0 * rounded[k] / budget) if budget else 0,
             "why": reasons[k], "measured": judged.get(k, ""),
             "detail": ("%s at %s a day" % (_n(n, "micro setup"), _money(daily))) if k == "meta" and n else ""}
            for k, _l, _w, _y in START]
    market = benchmarks.market_for(prof)
    exp = expected(rounded, chans, market)
    out = {"budget": budget, "rates": r, "rows": rows, "notes": notes, "judged": judged, "moved_from_meta": moved,
           "meta_setups": n, "meta_setups_why": why_n, "meta_unit": unit, "micro_daily": daily, "avatars": launch,
           "market": market, "expected": exp, "google_min": google_min, "meta_min_total": min_total,
           "stage_rates": stage_rates(ads)}
    if r["cpl"]:
        out["leads_at_breakeven"] = round(budget / r["cpl"], 1)
        out["contracts_at_breakeven"] = round(budget / r["cpl"] * r["l2c"], 2)
    return out


def _own(usd: float, row: dict) -> dict | None:
    """A channel's month from its own last 180 days, once it has 20 leads and spend behind it: one number each."""
    from inbound import benchmarks, roi
    leads, spend = int(row.get("leads") or 0), float(row.get("spend") or 0)
    if leads < benchmarks.MIN_OWN_LEADS or spend <= 0 or usd <= 0:
        return None
    per = spend / leads
    got = usd / per
    out = {"clicks": None, "leads": (got, got), "cpl": per, "qualified": None, "appointments": None, "contracts": None}
    for key, field in (("qualified", "qualified"), ("appointments", "appointment"), ("contracts", "contract")):
        n = int(row.get(field) or 0)
        if key == "contracts" and n < roi.MIN_CONTRACTS:
            continue
        if n:
            out[key] = (got * n / leads, got * n / leads)
    return out


def expected(rounded: dict, chans: dict, market: str = "mid") -> dict:
    """Planning ranges per channel and in total (benchmarks.expected), with a channel's own numbers in place of
    the planning ones once it has 20 leads behind it. Each channel carries "from": "planning" or "own"."""
    from inbound import benchmarks
    month = {"google_search": float(rounded.get("google_search") or 0), "meta": float(rounded.get("meta") or 0)}
    plan = benchmarks.expected(month, market)
    out = {}
    rate = benchmarks.PLAN
    for bucket, keys in MEASURED.items():
        row = (chans or {}).get(keys[0]) or {}
        own = _own(month[bucket], row)
        part = dict(plan[bucket], **{"from": "planning", "usd": month[bucket]})
        if own:
            leads = own["leads"]
            # A stage the channel has too few of to measure is carried from its own leads at the planning rate.
            fill = {"qualified": tuple(x * rate["qualified"][bucket] for x in leads),
                    "appointments": tuple(x * rate["appointment"][bucket] for x in leads),
                    "contracts": tuple(x / rate["leads_per_contract"][bucket] for x in leads)}
            part["leads"] = tuple(round(x, 1) for x in leads)
            for k in ("qualified", "appointments", "contracts"):
                part[k] = tuple(round(x, 1) for x in (own[k] if own.get(k) is not None else fill[k]))
            part.update({"from": "own", "cpl": round(own["cpl"], 2)})
        out[bucket] = part
    total = {"clicks": out["google_search"].get("clicks")}
    for k in ("leads", "qualified", "appointments", "contracts"):
        total[k] = tuple(round(out["google_search"][k][i] + out["meta"][k][i], 1) for i in (0, 1))
    out["total"] = total
    return out


def _span(pair, decimals: bool = False) -> str:
    """(8.3, 18.5) as "8 to 19"; a small figure keeps one decimal ("0.9 to 1.9"); a point as "about 14"."""
    lo, hi = pair
    small = decimals or hi < 10

    def f(x):
        return "{:g}".format(round(x, 1)) if small and x < 10 else "{:,.0f}".format(x)
    return ("about %s" % f(lo)) if round(lo, 1) == round(hi, 1) else "%s to %s" % (f(lo), f(hi))


def _funnel(c: dict) -> str:
    """One channel's month: clicks (Google only), leads, qualified leads, appointments and contracts."""
    bits = []
    if c.get("clicks"):
        bits.append("%s clicks" % _span(c["clicks"]))
    for key, word in (("leads", "leads"), ("qualified", "qualified"), ("appointments", "appointments")):
        if c.get(key) is not None:
            bits.append("%s %s" % (_span(c[key]), word))
    if c.get("contracts") is not None:
        bits.append("%s contracts" % _span(c["contracts"], decimals=True))
    return ", ".join(bits)


def expected_lines(p: dict) -> list[str]:
    """What the plan should buy a month, one line per paid channel with money and one for both together, with
    where the numbers come from."""
    from inbound import benchmarks
    e = p.get("expected") or {}
    if not e:
        return []
    lines, funded = [], []
    for bucket, name in (("google_search", "Google search"), ("meta", "Meta")):
        c = e.get(bucket) or {}
        usd = c.get("usd") or 0
        if not usd:
            continue
        funded.append(bucket)
        own = (", at your own %s a lead" % _money(c.get("cpl"))) if c.get("from") == "own" else ""
        lines.append("%s at %s a month%s: %s." % (name, _money(usd), own, _funnel(c)))
    if not lines:
        return ["What to expect a month: no money goes to the paid channels, so no clicks or leads are planned from them."]
    lines[0] = "What to expect a month. " + lines[0]
    if len(funded) > 1:
        t = e.get("total") or {}
        lines.append("Together: %s." % _funnel({k: t.get(k) for k in ("leads", "qualified", "appointments", "contracts")}))
    own = [n for b, n in (("google_search", "Google search"), ("meta", "Meta")) if (e.get(b) or {}).get("from") == "own"]
    if own:
        lines.append("%s from your own last 180 days; the rest are planning ranges for a market this size (%s). "
                     "Local SEO and content are not counted: they build over months." % (" and ".join(own), benchmarks.CAVEAT))
    else:
        lines.append("These are planning ranges for a market this size, for the paid channels only (local SEO and "
                     "content build over months): %s." % benchmarks.CAVEAT)
    return lines


def plan_lines(p: dict, ads: dict) -> list[str]:
    r = p["rates"]
    lines = []
    if r["fee"]:
        lines.append("Break-even: %s average fee x %s lead to contract (%s) x %s contract to close (%s) = %s a lead, "
                     "%s a contract." % (_money(r["fee"]), "{:.1f}%".format(100 * r["l2c"]), r["l2c_from"],
                                         "{:.0f}%".format(100 * r["c2c"]), r["c2c_from"], _money(r["cpl"]), _money(r["cpc"])))
        sr, src = p.get("stage_rates") or stage_rates(ads)
        lines.append("By stage, at %s a deal: %s a qualified lead (%s of them close) and %s an appointment (%s), "
                     "from %s." % (_money(r["fee"]), _money(r["fee"] * sr["qualified"]), "{:g}%".format(100 * sr["qualified"]),
                                   _money(r["fee"] * sr["appointment"]), "{:g}%".format(100 * sr["appointment"]), src))
    else:
        lines.append("No average fee in the profile (ads.average_fee), so break-even cannot be worked out; the split "
                     "below is the starting split, not a judgment.")
    if r["l2c"] == 0 and r["l2c_from"].startswith("measured"):
        lines.append("No contract yet from the inbound leads (%s): fix lead quality and follow-up before buying more "
                     "leads." % r["l2c_from"])
    lines.append("Plan for %s a month: %s." % (_money(p["budget"]), "; ".join(
        "%s %s (%d%%)" % (x["bucket"], _money(x["monthly"]), x["share_pct"]) for x in p["rows"])))
    lines += ["%s." % x.rstrip(".") for x in p["notes"]]
    if p.get("leads_at_breakeven") is not None:
        lines.append("At break-even that buys about %s lead%s and %s contract%s a month." % (
            "{:g}".format(p["leads_at_breakeven"]), "" if p["leads_at_breakeven"] == 1 else "s",
            "{:g}".format(p["contracts_at_breakeven"]), "" if p["contracts_at_breakeven"] == 1 else "s"))
    lines += expected_lines(p)
    for x in p["rows"]:
        if x["measured"]:
            lines.append("%s, last 180 days: %s." % (x["bucket"], x["measured"]))
    try:
        target = float((ads or {}).get("target_cost_per_contract") or 0)
    except (TypeError, ValueError):
        target = 0.0
    if target and r["cpc"]:
        lines.append("Your target of %s a contract sits %s break-even (%s)%s." % (
            _money(target), "under" if target <= r["cpc"] else "over", _money(r["cpc"]),
            ", so a contract at target makes money" if target <= r["cpc"] else ", so a contract at target loses money"))
    if "assumed" in (r["l2c_from"], r["c2c_from"]):
        lines.append("The assumed rates are the paid ads research's worked example; your own numbers replace them once "
                     "the last 180 days hold 20 leads (lead to contract) or 2 contracts (contract to close).")
    return lines


def run(task: dict) -> dict:
    from inbound import profile as prof_mod
    from ..autopilot import inbound_nova as nova
    p = store.payload_of(task)
    inputs = p.get("inputs") or {}
    budget = dollars(inputs.get("monthly_budget"))
    folder = _folder(task)
    if budget <= 0:
        return {"ok": False, "problem": "say the monthly budget in dollars, for example 3000", "run_dir": str(folder)}
    prof = prof_mod.load()
    ads = (prof or {}).get("ads") or {}
    want = setups(inputs.get("meta_setups"))
    rep = nova.build_report(180, now=NOW, crm=nova.crm_or_none(CRM), pol=nova.policy_or_none(), profile=prof,
                            max_reads=150, with_cohort=False)
    plan = make_plan(budget, ads, rep["roll"], meta_setups=want, profile=prof or {"ads": ads})
    lines = plan_lines(plan, ads)
    stem = "Inbound_Budget_%d_%s" % (int(budget), datetime.now().strftime("%Y%m%d"))
    nova.write_csv(folder / "files" / ("%s.csv" % stem), plan["rows"])
    (folder / "files" / ("%s.md" % stem)).write_text(
        "# Inbound budget plan, %s a month\n\n%s\n" % (_money(budget), "\n".join("- %s" % x for x in lines)), encoding="utf-8")
    missing = [] if prof else ["the business profile does not exist yet, so the fee and the target come from nowhere"]
    if inputs.get("meta_setups") not in (None, "") and want is None:
        missing.append("meta_setups %r is not a number of setups, so the plan chose its own" % str(inputs.get("meta_setups"))[:20])
    return {"ok": True, "budget": budget, "lines": lines, "plan": plan, "problems": missing + rep["problems"],
            "files": ["%s.csv" % stem, "%s.md" % stem], "run_dir": str(folder)}


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        return "Budget plan did not run: %s." % result.get("problem")
    lines = list(result.get("lines") or [])
    for x in (result.get("problems") or [])[:2]:
        lines.append("Problem: %s." % str(x).rstrip("."))
    links = [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]
    shown = [("%s: %s" % (n, u)) if u else n for n, u in links]
    if shown:
        lines.append("Files: " + "; ".join(shown))
    lines.append("Nothing changes in an ad account from here: a budget is the owner's call.")
    return "\n".join(lines)
