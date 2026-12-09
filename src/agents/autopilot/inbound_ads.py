"""The inbound team's paid ads, watched every morning and fed back from the CRM (Penn's stages, 2026-12-04; the
qualified stage, Data Manager, real time and the micro setups, 2026-12-07).

Four stage kinds:

  adswatch       daily. Yesterday's spend and leads from Google Ads and Meta, the month's pacing against the
                 monthly budget, cost per lead against the target and against what is normal for a market this
                 size (inbound.benchmarks), spend with no conversion (a drought: the tag or the upload is broken,
                 or the ads attract nobody), disapproved ads, campaigns switched on but not serving, the Meta
                 token's health, creative people have seen too often, the Google bidding step the account has
                 earned (inbound.bidding), the Meta goal its lead volume supports, the share of leads carrying each
                 match key (inbound.tracking.coverage), and each Meta micro setup (one ad set, one creative,
                 $50 a day to start) judged on its cost per QUALIFIED lead from the CRM: a step up, a step back or
                 a pause is staged as an ads_change item (action meta_budget) for a person to release. Each day it
                 reads is kept as a snapshot (inbound.history, sources "google_ads" and "meta").
  searchterms    weekly. What people typed before a Google ad showed, run through the seller negative list:
                 every term worth a negative, never one that would block a keyword the campaign bids on, staged as
                 batch kind ads_change for a person to release.
  adconversions  daily, the safety net. Inbound leads whose DataSift record reached a stage since it was last
                 sent (qualified, appointment, offer, contract, closed), sent back so the ads learn what a real
                 seller looks like: Google through the Data Manager API (the click id, else the hashed email and
                 phone) and Meta as CRM events (the lead ad's id, the hashed email and phone); plus Meta's
                 server-side Lead for a clean lead of the last 7 days that intake did not send. Staged as batch
                 kind ad_conversions, or sent at once when the stage is live with auto_release true.
  adconvnow      every 15 minutes in business hours, fast lane. The same conversions, read from the status
                 changes in the brain's copy of the account log (no DataSift setup), plus the records the optional
                 DataSift sequence queued (workflow ad_conversion_now). Both call fire_for_record.

and the release functions for the two batch kinds (agents/release.py routes them here):

  release_ads_change       a negative is checked again (not already there, not blocking a keyword the campaign
                           bids on) and added; a Meta budget step re-reads the ad set, refuses when its budget
                           was changed in the last 24 hours or no longer reads what the watch saw, else sets the
                           new daily budget (0 pauses it) and reads it back.
  release_ad_conversions   each conversion is checked again (the record still at that stage, the person has not
                           declined ad data use, not sent before) and goes up through _upload_items, the one path
                           auto_release uses too.

Nothing here posts, spends or changes an ad account on its own: the watch stages, the conversion stages stage,
and only a stage the owner made live with auto_release true sends without a person. Consent is the person's
own (inbound.tracking.ad_consent): a person who declined ad data use is never sent, and an unknown answer is
left out of the upload rather than written as granted.

What counts as a stage, by status as this account spells it (each list a stage setting):
  qualified    Hot Lead, Warm Lead, Cold Lead
  appointment  underwrite, appointment, Appointment Set, Appointment Booked
  offer        (empty by default, so the stage is skipped until the account names its offer status)
  contract     under_contract, transactions
  closed       closed, close_out
"sold" is NOT a closing here: in this account it means the house sold to someone else after it became a lead
(the sold guard), and telling an ad platform that lead closed would teach it the wrong seller.
"""
from __future__ import annotations

import calendar
import difflib
import ipaddress
import json
import logging
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import ledger
from .. import config

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import bidding, datamanager, gads, history, keywords, meta, tracking  # noqa: E402
from inbound import profile as profile_mod  # noqa: E402

log = logging.getLogger(__name__)

KIND_CHANGE = "ads_change"
KIND_CONV = "ad_conversions"
CONV_STAGE = "inbound_ad_conversions"      # every ad_conversions batch carries this stage id
PROFILE = None            # the selftest puts the invented example here; None reads inbound.profile.load()
CRM = None                # the releases' DataSift reader when none is passed (the selftest's fake); None builds one
POLICY = None             # the playbook the releases read their settings from; None loads team/autopilot.yaml
LOG = None                # the log copy the fast stage reads; None is agents.autopilot.activity (tests set a fake)
STAGES = ("qualified", "appointment", "offer", "contract", "closed")
STAGE_RANK = {s: i + 1 for i, s in enumerate(STAGES)}
LEAD_STAGE = "lead"       # Meta's first event: server-side, only for a lead that passed the junk checks
LEAD_EVENT = "Lead"
SKIP_STATUSES = ("duplicate", "test", "empty", "unfetched")
GENERIC = {"daily_usd", "max_records", "lane", "gate_allow", "fast_lane", "slack", "covers", "read_fields", "summary"}

WATCH = {"window_days": 7, "pace_high": 1.15, "pace_low": 0.6, "min_day": 5, "cpl_over": 1.3, "drought_days": 3,
         "drought_usd": 0.0, "frequency_max": 3.0, "token_warn_days": 7, "google": True, "meta": True,
         "google_monthly_budget": 0.0, "meta_monthly_budget": 0.0, "lines": 12, "micro": True}
TERMS = {"days": 7, "min_cost": 0.0, "max_items": 40, "lines": 8}
# Google matches a conversion uploaded without a click id (a hashed email or phone, enhanced conversions
# for leads) only within 63 days of the lead; a click id keeps the 90-day lookback (verified 2026-12-07).
ECL_MAX_AGE_DAYS = 63
CONV = {"lookback_days": 90, "max_records": 150, "platforms": ["google", "meta"], "currency": "USD",
        "qualified_statuses": ["Hot Lead", "Warm Lead", "Cold Lead"],
        "appointment_statuses": ["underwrite", "appointment", "Appointment Set", "Appointment Booked"],
        "offer_statuses": [],
        "contract_statuses": ["under_contract", "transactions"], "closed_statuses": ["closed", "close_out"],
        "google_actions": {}, "meta_dataset": "", "values": {},
        "event_names": {"qualified": "Qualified Lead", "appointment": "Appointment Set", "offer": "Offer Made",
                        "contract": "Contract Signed", "closed": "Deal Closed"},
        "meta_max_age_days": 7, "lines": 8, "auto_release": False, "google_upload": ""}
FAST = {"conversions_stage": CONV_STAGE, "lookback_days": 90, "max_records": 40, "max_calls": 60, "lines": 8}
KNOWN = {"adswatch": set(WATCH), "searchterms": set(TERMS), "adconversions": set(CONV), "adconvnow": set(FAST)}

# The inbound store's kv keys (inbound.history). Builder C's inbound_doctor reads DM_LAST_ERROR.
SENT_MARK = "adconv:%s:%s"                # platform, lead id -> the highest stage rank sent
LEAD_MARK = "adconv:meta_lead:"           # lead id -> when Meta's Lead went
STAGE_MARK = "lead_stage:"                # lead id -> the highest stage rank the record reached (the watch reads it)
UPLOAD_MARK = "inbound:upload:google:"    # lead id:stage -> when it went to Google (the bidding step counts these)
DM_REQ = "inbound:dm:req:"                # a Data Manager request id -> {"at", "items"} until its status is read
DM_LAST_ERROR = "inbound:dm:last_error"   # {"at", "error", "reason", "fix"}
DM_LAST_OK = "inbound:dm:last_ok"
PENDING = "inbound:conv_now:pending:"     # a record the DataSift webhook named, for the next quarter-hourly run
NOW_MARK = "inbound:conv_now:through"     # how far the quarter-hourly stage has read the log copy
BUDGET_MARK = "meta_budget:"              # an ad set id -> when a release last changed its budget
DM_CHECKS_PER_RUN = 10
DM_STUCK_HOURS = 24
BUDGET_GAP_HOURS = 24


# ---------------------------------------------------------------------- settings and checks
def _profile() -> dict:
    return PROFILE if PROFILE is not None else profile_mod.load()


def _settings(st, defaults: dict) -> dict:
    out = {}
    for k, v in defaults.items():
        got = st.get(k) if hasattr(st, "get") else None
        out[k] = v if got is None else got
    return out


def watch_settings(st) -> dict:
    return _settings(st, WATCH)


def terms_settings(st) -> dict:
    return _settings(st, TERMS)


def conv_settings(st) -> dict:
    return _settings(st, CONV)


def fast_settings(st) -> dict:
    return _settings(st, FAST)


def _params(st) -> dict:
    return dict(getattr(st, "params", None) or {})


def block_problems(st) -> list[str]:
    """What is wrong with an adswatch, searchterms, adconversions or adconvnow block, in the playbook checker's
    words. A near-miss typo fails `autopilot check` instead of being read as a default; generic keys pass."""
    sid = getattr(st, "id", "") or "this stage"
    kind = getattr(st, "kind", "")
    out: list[str] = []

    def say(text: str) -> None:
        out.append("stage %s: %s" % (sid, text))

    known = KNOWN.get(kind, set())
    for k in _params(st):
        if k in known or k in GENERIC:
            continue
        near = difflib.get_close_matches(k, sorted(known | GENERIC), n=1, cutoff=0.8)
        if near:
            say("%r is not a setting; did you mean %s?" % (k, near[0]))
    defaults = {"adswatch": WATCH, "searchterms": TERMS, "adconversions": CONV, "adconvnow": FAST}.get(kind, {})
    s = _settings(st, defaults)
    for k, v in defaults.items():
        if isinstance(v, bool):
            if not isinstance(s[k], bool):
                say("%s must be true or false" % k)
        elif isinstance(v, (int, float)):
            if not isinstance(s[k], (int, float)) or isinstance(s[k], bool) or s[k] < 0:
                say("%s must be a number of zero or more" % k)
    if kind == "adswatch" and all(isinstance(s[k], (int, float)) and not isinstance(s[k], bool)
                                  for k in ("pace_low", "pace_high")) and s["pace_low"] >= s["pace_high"]:
        say("pace_low must be under pace_high")
    if kind == "adconversions":
        bad = [x for x in s["platforms"] or [] if x not in ("google", "meta")] if isinstance(s["platforms"], list) else ["?"]
        if bad:
            say("platforms lists google and meta only (has %s)" % bad)
        seen: dict[str, str] = {}
        for stage in STAGES:
            key = "%s_statuses" % stage
            if not isinstance(s[key], list) or not all(isinstance(x, str) for x in s[key]):
                say("%s must be a list of statuses as this account spells them" % key)
                continue
            for x in s[key]:
                low = x.strip().lower()
                if low in seen and seen[low] != stage:
                    say("%s is in both %s_statuses and %s_statuses; a status is one stage" % (x, seen[low], stage))
                seen.setdefault(low, stage)
        if isinstance(s["closed_statuses"], list) and any(str(x).strip().lower() == "sold" for x in s["closed_statuses"]):
            say("closed_statuses must not hold sold: in this account sold means someone else bought the house")
        for key in ("google_actions", "values", "event_names"):
            if not isinstance(s[key], dict):
                say("%s must map the stages (qualified, appointment, offer, contract, closed) to a value" % key)
            elif set(s[key]) - set(STAGES):
                say("%s names %s; the stages are %s" % (key, sorted(set(s[key]) - set(STAGES)), ", ".join(STAGES)))
        if isinstance(s["values"], dict):
            for k, v in s["values"].items():
                if not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0:
                    say("values.%s must be a dollar figure of zero or more (0 uses the fee times the close rate)" % k)
        if str(s["google_upload"] or "").strip() not in ("",) + gads.UPLOAD_MODES:
            say("google_upload is data_manager or ads_api (or left out for INBOUND_GOOGLE_UPLOAD)")
    if kind == "adconvnow" and not str(s["conversions_stage"] or "").strip():
        say("conversions_stage names the adconversions stage whose settings this stage uses")
    return out


# ---------------------------------------------------------------------- small helpers
def _yesterday(ctx) -> date:
    return ctx.now.astimezone(ZoneInfo(ctx.policy.tz)).date() - timedelta(days=1)


def _money(v) -> str:
    return "$" + "{:,.2f}".format(float(v or 0)) if float(v or 0) < 100 else "$" + "{:,.0f}".format(float(v or 0))


def _dollars(v) -> str:
    return "$" + "{:,.0f}".format(float(v or 0))


def _day_name(d: date) -> str:
    return "%s %s %d" % (d.strftime("%a"), d.strftime("%b"), d.day)


def _iso(raw) -> datetime | None:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    s = str(raw or "").strip()
    if not s:
        return None
    s = re.sub(r"([+-][0-9]{2})([0-9]{2})$", r"\1:\2", s.replace("Z", "+00:00"))
    try:
        w = datetime.fromisoformat(s)
    except ValueError:
        return None
    return w if w.tzinfo else w.replace(tzinfo=timezone.utc)


def _stamp(w: datetime) -> str:
    return w.astimezone(timezone.utc).isoformat(timespec="seconds")


def _pace(spent: float, budget: float, day: date) -> float | None:
    """Spend so far over what the month's budget allows by the end of `day` (1.0 is on pace)."""
    dim = calendar.monthrange(day.year, day.month)[1]
    expected = float(budget or 0) * day.day / dim
    return (float(spent or 0) / expected) if expected > 0 else None


def _pace_words(pace: float | None, st: dict) -> str:
    if pace is None:
        return ""
    if pace > st["pace_high"]:
        return "ahead of pace (%d%%)" % round(pace * 100)
    if pace < st["pace_low"]:
        return "behind pace (%d%%)" % round(pace * 100)
    return "on pace (%d%%)" % round(pace * 100)


def _budgets(st: dict, p: dict) -> tuple[float, float, float]:
    ads = p.get("ads") or {}
    g = float(st["google_monthly_budget"] or ads.get("google_monthly_budget") or 0)
    m = float(st["meta_monthly_budget"] or ads.get("meta_monthly_budget") or 0)
    total = float(ads.get("monthly_budget") or 0)
    return g, m, total


def _benchmark_line(metric: str, value: float, p: dict) -> str:
    """Builder C's what-is-normal sentence for a figure (inbound.benchmarks), or '' when none is kept."""
    if not value:
        return ""
    try:
        from inbound import benchmarks
        word, words = benchmarks.judge(metric, value, benchmarks.market_for(p))
    except Exception:  # noqa: BLE001  (no benchmarks module on this install yet)
        return ""
    return str(words) if word in ("low", "normal", "high") else ""


# ---------------------------------------------------------------------- the marks the stages keep
def _sent_rank(platform: str, lead_id) -> int:
    try:
        return int(history.kv_get(SENT_MARK % (platform, lead_id), "0") or 0)
    except ValueError:
        return 0


def _mark_sent(platform: str, lead_id, rank: int) -> None:
    if rank > _sent_rank(platform, lead_id):
        history.kv_set(SENT_MARK % (platform, lead_id), str(rank))


def _lead_sent(lead_id) -> bool:
    return bool(history.kv_get(LEAD_MARK + str(lead_id), ""))


def stage_mark(lead_id) -> int:
    """The highest stage rank this lead's record has reached, as the conversion stages last read it."""
    try:
        return int(history.kv_get(STAGE_MARK + str(lead_id), "0") or 0)
    except ValueError:
        return 0


def _mark_stage(lead_id, rank: int) -> None:
    if rank > stage_mark(lead_id):
        history.kv_set(STAGE_MARK + str(lead_id), str(rank))


# ---------------------------------------------------------------------- the micro setups (Meta ad sets)
_LADDER = (50.0, 100.0, 150.0, 200.0)      # used only until inbound.metaspec carries the ladder


def _next_rung(current: float) -> float:
    try:
        from inbound import metaspec
        if hasattr(metaspec, "next_rung"):
            return float(metaspec.next_rung(current))
    except Exception:  # noqa: BLE001
        pass
    for r in _LADDER:
        if current < r - 0.5:
            return r
    return min(250.0, round(current * 1.2, 2))


def _prev_rung(current: float) -> float:
    try:
        from inbound import metaspec
        if hasattr(metaspec, "prev_rung"):
            return float(metaspec.prev_rung(current))
    except Exception:  # noqa: BLE001
        pass
    lower = [r for r in _LADDER if r < current - 0.5]
    return lower[-1] if lower else 0.0


def judge_budget(stats: dict, target: float, best: float | None) -> dict:
    """One ad set's verdict and the budget it moves to: inbound.metaspec.judge_budget (builder A's ladder), else
    round 1's metaspec.judge with the rung worked out here. {"verdict", "why", "daily_now", "daily_next"}."""
    now_d = float(stats.get("daily_budget") or 0)
    try:
        from inbound import metaspec
    except ImportError:
        metaspec = None
    fn = getattr(metaspec, "judge_budget", None)
    if callable(fn):
        try:
            got = fn(stats, target, best)
            if isinstance(got, dict) and got.get("verdict"):
                return {"verdict": str(got["verdict"]), "why": str(got.get("why") or ""),
                        "daily_now": float(got.get("daily_now") if got.get("daily_now") is not None else now_d),
                        "daily_next": float(got.get("daily_next") if got.get("daily_next") is not None else now_d)}
        except Exception:  # noqa: BLE001  (a judge that cannot read the numbers holds)
            return {"verdict": "hold", "why": "", "daily_now": now_d, "daily_next": now_d}
    verdict, why = ("hold", "")
    if metaspec is not None and hasattr(metaspec, "judge"):
        try:
            verdict, why = metaspec.judge(stats, target, best)
        except Exception:  # noqa: BLE001
            verdict, why = "hold", ""
    verdict = {"raise": "step_up"}.get(verdict, verdict)
    nxt = now_d
    if verdict == "step_up":
        nxt = _next_rung(now_d)
    elif verdict == "step_back":
        nxt = _prev_rung(now_d)
    elif verdict == "pause":
        nxt = 0.0
    return {"verdict": verdict, "why": why, "daily_now": now_d, "daily_next": nxt}


def _meta_lead(row: dict, body: dict) -> bool:
    return (str(row.get("channel") or "") == "meta" or str(body.get("channel") or "") == "meta"
            or str(body.get("source_form") or row.get("source") or "") in ("meta_lead_ad", "facebook_lead_ad"))


def qualified_by_adset(since: date, day: date) -> dict[str, dict]:
    """Qualified leads per Meta ad set: the ad set from the lead's own attribution (a lead ad's adset_id, or a
    site lead's utm_term set to {{adset.id}}), counted when the conversion stages marked its record at the
    qualified stage or past it. {adset id: {"life", "d3", "d7"}} by the day the lead arrived."""
    out: dict[str, dict] = {}
    d3, d7 = (day - timedelta(days=2)).isoformat(), (day - timedelta(days=6)).isoformat()
    for row in history.leads_full_since(since.isoformat()):
        if str(row.get("status") or "") in SKIP_STATUSES:
            continue
        body = row.get("body") if isinstance(row.get("body"), dict) else {}
        if not _meta_lead(row, body):
            continue
        attr = body.get("attribution") or {}
        aid = next((str(v) for v in (attr.get("adset_id"), attr.get("utm_term")) if re.fullmatch(r"[0-9]{6,25}", str(v or ""))), "")
        if not aid or stage_mark(row["id"]) < STAGE_RANK["qualified"]:
            continue
        got = str(row.get("received_at") or "")[:10]
        if not got or got > day.isoformat():
            continue
        c = out.setdefault(aid, {"life": 0, "d3": 0, "d7": 0})
        c["life"] += 1
        if got >= d7:
            c["d7"] += 1
        if got >= d3:
            c["d3"] += 1
    return out


def micro_setups(graph, account: str, p: dict, day: date, now: datetime, week_rows: list | None = None) -> dict:
    """Every live Meta ad set judged as a micro setup on its cost per qualified lead. Reads the ad sets (budget,
    start), their lifetime results, 7 days by day, and the week's reach. Read only. {"rows", "problems"}."""
    out: dict = {"rows": [], "problems": []}
    try:
        sets = [s for s in meta.adsets(graph, account)
                if s.get("id") and str(s.get("effective_status") or s.get("status") or "").upper() == "ACTIVE"]
    except meta.MetaError as exc:
        out["problems"].append("could not read the Meta ad sets' budgets (%s)" % str(exc)[:160])
        return out
    if not sets:
        return out
    starts = [t for t in (_iso(s.get("start_time")) for s in sets) if t]
    first = min(starts).date() if starts else day - timedelta(days=30)
    first = max(first, day - timedelta(days=1100))      # Meta keeps about 37 months of insights
    w_start = day - timedelta(days=6)
    try:
        life = {r["adset_id"]: r for r in meta.insights(graph, account, first.isoformat(), day.isoformat(), level="adset")}
        daily = meta.insights(graph, account, w_start.isoformat(), day.isoformat(), level="adset", daily=True)
        week = week_rows if week_rows is not None else meta.insights(graph, account, w_start.isoformat(), day.isoformat(),
                                                                     level="adset")
    except meta.MetaError as exc:
        out["problems"].append("could not read the Meta ad sets' results (%s)" % str(exc)[:160])
        return out
    weekly = {r["adset_id"]: r for r in week or []}
    d3 = (day - timedelta(days=2)).isoformat()
    spend3: Counter = Counter()
    spend7: Counter = Counter()
    for r in daily:
        spend7[r["adset_id"]] += float(r.get("spend") or 0)
        if str(r.get("day") or r.get("start") or "") >= d3:
            spend3[r["adset_id"]] += float(r.get("spend") or 0)
    qual = qualified_by_adset(first, day)
    target = float((p.get("ads") or {}).get("target_cpl") or 0)
    cpls = [float((life.get(s["id"]) or {}).get("spend") or 0) / qual[s["id"]]["life"]
            for s in sets if (qual.get(s["id"]) or {}).get("life")]
    best = min(cpls) if cpls else None
    for s in sets:
        aid = s["id"]
        began = _iso(s.get("start_time"))
        hours = max(0.0, (now - began).total_seconds() / 3600.0) if began else 0.0
        lr, wr, q = life.get(aid) or {}, weekly.get(aid) or {}, qual.get(aid) or {}
        stats = {"spend": round(float(lr.get("spend") or 0), 2), "leads": int(q.get("life") or 0), "hours_live": hours,
                 "days_live": round(hours / 24.0, 1), "impressions": int(lr.get("impressions") or 0),
                 "link_ctr": lr.get("link_ctr"), "weekly_frequency": wr.get("frequency"),
                 "spend_3d": round(spend3[aid], 2), "leads_3d": int(q.get("d3") or 0),
                 "spend_7d": round(spend7[aid], 2), "leads_7d": int(q.get("d7") or 0),
                 "daily_budget": float(s.get("daily") or 0)}
        # One change per ad set per day: the last budget a release set here, or the ad set's own last edit.
        changed = [t for t in (_iso(history.kv_get(BUDGET_MARK + aid, "")), _iso(s.get("updated_time"))) if t and t <= now]
        if changed:
            stats["hours_since_change"] = round((now - max(changed)).total_seconds() / 3600.0, 1)
        v = judge_budget(stats, target, best)
        out["rows"].append(dict(v, adset_id=aid, name=str(s.get("name") or aid), stats=stats))
    order = {"pause": 0, "step_back": 1, "step_up": 2, "rotate": 3, "fix_hook": 4, "refresh": 5, "hold": 6, "too_early": 7}
    out["rows"].sort(key=lambda r: (order.get(r["verdict"], 8), r["name"]))
    return out


def verdict_words(r: dict) -> str:
    v, why = r.get("verdict"), str(r.get("why") or "").strip()
    now_d, nxt = float(r.get("daily_now") or 0), float(r.get("daily_next") or 0)
    tail = (" (%s)" % why) if why else ""
    if v == "step_up":
        return "step up from %s to %s a day" % (_dollars(now_d), _dollars(nxt))
    if v == "step_back":
        return "step back from %s to %s a day" % (_dollars(now_d), _dollars(nxt))
    if v == "pause":
        return "pause it%s" % tail
    if v == "too_early":
        return "too early to judge%s" % tail
    if v == "rotate":
        return "rotate it out for the next angle on the bench%s" % tail
    if v == "fix_hook":
        return "fix the first few seconds%s" % tail
    if v == "refresh":
        return "refresh its opening%s" % tail
    return "hold at %s a day" % _dollars(now_d)


def micro_line(r: dict, target: float) -> str:
    """'AS02 Inherited house: $147 over 3 days, 2 qualified leads at $74, under the $210 target: step up from $50
    to $100 a day'."""
    s = r.get("stats") or {}
    l3, sp3 = int(s.get("leads_3d") or 0), float(s.get("spend_3d") or 0)
    part = "%s: %s over 3 days, %d qualified lead%s" % (r.get("name") or r.get("adset_id"), _dollars(sp3), l3,
                                                        "" if l3 == 1 else "s")
    if l3:
        cpl = sp3 / l3
        part += " at %s" % _dollars(cpl)
        if target:
            part += ", %s the %s target" % ("under" if cpl <= target else "over", _dollars(target))
    elif target:
        part += " (target %s)" % _dollars(target)
    return "%s: %s" % (part, verdict_words(r))


def budget_item(r: dict, day: date) -> dict | None:
    """The ads_change item a step up, a step back or a pause stages: the release sets the ad set's daily budget
    from `from` to `to` (0 pauses it). None when the verdict changes nothing."""
    if r.get("verdict") not in ("step_up", "step_back", "pause"):
        return None
    frm = round(float(r.get("daily_now") or 0), 2)
    to = 0.0 if r["verdict"] == "pause" else round(float(r.get("daily_next") or 0), 2)
    if abs(to - frm) < 0.01:
        return None
    return {"key": "meta_budget|%s|%s" % (r["adset_id"], day.isoformat()), "platform": "meta", "action": "meta_budget",
            "adset_id": str(r["adset_id"]), "adset": str(r.get("name") or ""), "from": frm, "to": to,
            "verdict": r["verdict"], "why": str(r.get("why") or "")[:200]}


# ---------------------------------------------------------------------- the steps and the coverage
def upload_counts(now: datetime, days: int = 30) -> dict:
    """Uploads that went to Google in the window: Qualified Lead ones, and value-bearing ones near the deal
    (appointment or later), for the bidding step."""
    since = _stamp(now - timedelta(days=days))
    q = v = 0
    for row in history.kv_items(UPLOAD_MARK, limit=20000):
        if str(row.get("value") or "") < since:
            continue
        stage = str(row.get("key") or "").rsplit(":", 1)[-1]
        if stage == "qualified":
            q += 1
        if STAGE_RANK.get(stage, 0) >= STAGE_RANK["appointment"]:
            v += 1
    return {"qualified_30d": q, "value_30d": v}


def google_counts(last30: dict, now: datetime) -> dict:
    conv = float((last30 or {}).get("conversions") or 0)
    cost = float((last30 or {}).get("cost") or 0)
    return dict(upload_counts(now), conversions_30d=conv, cpa_30d=round(cost / conv, 2) if conv else 0.0)


def _recent_bodies(now: datetime, days: int = 30) -> list[dict]:
    out = []
    for row in history.leads_full_since(_stamp(now - timedelta(days=days)).replace("+00:00", "Z")):
        if str(row.get("status") or "") in SKIP_STATUSES:
            continue
        b = dict(row.get("body") if isinstance(row.get("body"), dict) else {})
        if row.get("record_uuid"):
            b.setdefault("record_uuid", row["record_uuid"])
        b.setdefault("channel_detail", row.get("channel") or "")
        out.append(b)
    return out


def meta_counts(last30: dict, now: datetime, p: dict) -> dict:
    instant = bool((p.get("ads") or {}).get("meta_instant_form")) or any(
        b.get("source_form") in ("meta_lead_ad", "facebook_lead_ad") for b in _recent_bodies(now))
    return {"leads_30d": float((last30 or {}).get("leads") or 0), "instant_form": instant}


def coverage_30d(now: datetime, days: int = 30) -> dict:
    """The match keys on the last 30 days' leads (inbound.tracking.coverage), repeats and tests left out."""
    return tracking.coverage(_recent_bodies(now, days))


# ---------------------------------------------------------------------- adswatch
def _google_watch(ctx, st: dict, p: dict, day: date, start: date) -> dict | None:
    ads = gads.client(p)
    if not ads.ready():
        return {"connected": False, "missing": ads.missing()}
    out = {"connected": True, "findings": [], "lines": []}
    try:
        rows = gads.campaign_report(ads, start.isoformat(), day.isoformat())
    except gads.AdsError as exc:
        ctx.out.problem("could not read Google Ads spend (%s)" % str(exc)[:200])
        return dict(out, read=False)
    out["read"] = True
    daily = gads.by_day(rows)
    d = start
    while d <= day:                     # every day read is kept, a day with no spend as zero
        key = d.isoformat()
        history.snapshot("google_ads", key, dict(daily.get(key) or {"cost": 0.0, "clicks": 0, "impressions": 0,
                                                                     "conversions": 0.0, "value": 0.0, "cpl": None,
                                                                     "campaigns": []},
                                                 spend=(daily.get(key) or {}).get("cost", 0.0), read_at=history.now()))
        d += timedelta(days=1)
    month = day.replace(day=1).isoformat()
    out["yesterday"] = gads.totals([r for r in rows if r["day"] == day.isoformat()])
    out["mtd"] = gads.totals([r for r in rows if r["day"] >= month])
    recent_from = (day - timedelta(days=int(st["drought_days"]) - 1)).isoformat()
    out["recent"] = gads.totals([r for r in rows if r["day"] >= recent_from])
    out["last30"] = gads.totals([r for r in rows if r["day"] >= (day - timedelta(days=29)).isoformat()])
    camps: dict[str, dict] = {}
    for r in rows:
        if r["day"] == day.isoformat():
            c = camps.setdefault(r["campaign"], {"cost": 0.0, "conversions": 0.0})
            c["cost"] += r["cost"]
            c["conversions"] += r["conversions"]
    out["campaigns"] = sorted(camps.items(), key=lambda kv: -kv[1]["cost"])
    try:
        bad = gads.disapproved(gads.ads_policy(ads))
        by_campaign: dict[str, list] = {}
        for a in bad:
            by_campaign.setdefault(a["campaign"], []).append(a)
        for camp, ads_bad in by_campaign.items():
            topics = sorted({t for a in ads_bad for t in a["topics"]})
            out["findings"].append("Google disapproved %d ad%s in %s%s: fix the text in Google Ads (an ad Google refused "
                                   "shows to nobody)" % (len(ads_bad), "" if len(ads_bad) == 1 else "s", camp,
                                                         (" (%s)" % ", ".join(topics).lower().replace("_", " ")) if topics else ""))
    except gads.AdsError as exc:
        ctx.out.problem("could not read the Google ads' policy status (%s)" % str(exc)[:160])
    try:
        out["findings"] += gads.serving_problems(gads.campaign_health(ads))
    except gads.AdsError as exc:
        ctx.out.problem("could not read whether the Google campaigns are serving (%s)" % str(exc)[:160])
    return out


def _meta_watch(ctx, st: dict, p: dict, day: date, start: date) -> dict | None:
    graph = meta.client()
    account = meta.account_id((p.get("ads") or {}).get("meta_ad_account"))
    if not graph.ready() or not account:
        missing = list(graph.missing()) + ([] if account else ["ads.meta_ad_account"])
        return {"connected": False, "missing": missing}
    out = {"connected": True, "findings": [], "lines": []}
    th = meta.token_health(graph)
    if not th.get("ok"):
        ctx.out.problem("could not use the Meta token: %s" % th.get("why", "")[:200])
        return dict(out, read=False)
    left = th.get("days_left")
    if left is not None and left <= float(st["token_warn_days"]):
        out["findings"].append("The Meta token expires in %d day%s: make a new system user token and set "
                               "META_ACCESS_TOKEN before it lapses" % (max(0, int(left)), "" if int(left) == 1 else "s"))
    try:
        acct = meta.account_health(graph, account)
        if not acct.get("ok"):
            out["findings"].append("The Meta ad account is %s, so no ad is delivering" % acct.get("status"))
    except meta.MetaError as exc:
        ctx.out.problem("could not read the Meta ad account (%s)" % str(exc)[:160])
    try:
        rows = meta.insights(graph, account, start.isoformat(), day.isoformat(), level="campaign", daily=True)
    except meta.MetaError as exc:
        ctx.out.problem("could not read Meta spend (%s)" % str(exc)[:200])
        return dict(out, read=False)
    out["read"] = True
    daily = meta.by_day(rows)
    d = start
    while d <= day:
        key = d.isoformat()
        history.snapshot("meta", key, dict(daily.get(key) or {"spend": 0.0, "impressions": 0, "clicks": 0,
                                                               "link_clicks": 0, "leads": 0.0, "cpl": None,
                                                               "link_ctr": None, "campaigns": []}, read_at=history.now()))
        d += timedelta(days=1)
    month = day.replace(day=1).isoformat()
    out["yesterday"] = meta.totals([r for r in rows if r["day"] == day.isoformat()])
    out["mtd"] = meta.totals([r for r in rows if r["day"] >= month])
    recent_from = (day - timedelta(days=int(st["drought_days"]) - 1)).isoformat()
    out["recent"] = meta.totals([r for r in rows if r["day"] >= recent_from])
    out["last30"] = meta.totals([r for r in rows if r["day"] >= (day - timedelta(days=29)).isoformat()])
    camps: dict[str, dict] = {}
    for r in rows:
        if r["day"] == day.isoformat():
            c = camps.setdefault(r["campaign"], {"cost": 0.0, "conversions": 0.0})
            c["cost"] += r["spend"]
            c["conversions"] += r["leads"]
    out["campaigns"] = sorted(camps.items(), key=lambda kv: -kv[1]["cost"])
    week = None
    try:
        week = meta.insights(graph, account, (day - timedelta(days=6)).isoformat(), day.isoformat(), level="adset")
        for a in week:
            if a["frequency"] > float(st["frequency_max"]) and a["impressions"] >= 500:
                out["findings"].append("Meta ad set %s reached each person %.1f times this week: refresh its opening "
                                       "(a new first few seconds on the same video)" % (a["adset"] or a["adset_id"], a["frequency"]))
    except meta.MetaError as exc:
        ctx.out.problem("could not read the Meta ad sets' reach (%s)" % str(exc)[:160])
    try:
        for a in meta.flagged(meta.ads_status(graph, account)):
            why = "; ".join(a["feedback"])[:160]
            out["findings"].append("Meta %s ad %s%s: fix it in Ads Manager" % (
                meta.FLAGGED.get(a["effective_status"], "flagged"), a["ad"] or a["ad_id"], (" (%s)" % why) if why else ""))
    except meta.MetaError as exc:
        ctx.out.problem("could not read the Meta ads' review status (%s)" % str(exc)[:160])
    if st["micro"]:
        out["micro"] = micro_setups(graph, account, p, day, ctx.now, week_rows=week)
    return out


def _judge_platform(name: str, part: dict, st: dict, p: dict, day: date, budget: float) -> list[str]:
    """Findings from a platform's numbers: pacing, cost per lead against target, a conversion drought."""
    out: list[str] = []
    ads = p.get("ads") or {}
    target = float(ads.get("target_cpl") or 0)
    mtd, recent = part.get("mtd") or {}, part.get("recent") or {}
    spent = float(mtd.get("cost", mtd.get("spend", 0)) or 0)
    got = float(mtd.get("conversions", mtd.get("leads", 0)) or 0)
    word = "conversion" if name == "Google" else "lead"
    if budget and day.day >= int(st["min_day"]):
        pace = _pace(spent, budget, day)
        if pace is not None and pace > st["pace_high"]:
            out.append("%s has spent %s of its %s monthly budget, %d%% of the pace for the %s: it will run out early "
                       "unless the daily budgets come down" % (name, _money(spent), _money(budget), round(pace * 100),
                                                                _day_name(day)))
        elif pace is not None and pace < st["pace_low"]:
            out.append("%s has spent %s of its %s monthly budget, only %d%% of the pace: check for paused campaigns, "
                       "disapproved ads or bids too low to show" % (name, _money(spent), _money(budget), round(pace * 100)))
    if target and spent >= target:
        if not got and spent >= 2 * target:
            out.append("%s spent %s this month with no %s, against a %s target cost per lead" % (
                name, _money(spent), word, _money(target)))
        elif got and spent / got > target * float(st["cpl_over"]):
            out.append("%s is at %s a %s this month against a %s target" % (name, _money(spent / got), word, _money(target)))
    r_spent = float(recent.get("cost", recent.get("spend", 0)) or 0)
    r_got = float(recent.get("conversions", recent.get("leads", 0)) or 0)
    floor = float(st["drought_usd"] or 0) or max(50.0, target)
    if r_spent >= floor and not r_got:
        out.append("%s spent %s in the last %d days with no %s recorded: check that the conversion tag fires and that "
                   "closed deals are being uploaded before touching bids" % (name, _money(r_spent), int(st["drought_days"]), word))
    return out


def run_adswatch(ctx) -> None:
    st = watch_settings(ctx.stage)
    p = _profile()
    if not (p.get("business") or {}).get("name"):
        ctx.out.problem("the inbound business profile has not been set up, so the ads cannot be judged "
                        "(team/inbound_profile.example.json shows every key)")
        return
    day = _yesterday(ctx)
    start = min(day.replace(day=1), day - timedelta(days=int(st["window_days"]) - 1), day - timedelta(days=29))
    g = _google_watch(ctx, st, p, day, start) if st["google"] else None
    m = _meta_watch(ctx, st, p, day, start) if st["meta"] else None
    connected = [x for x in (g, m) if x and x.get("connected")]
    if not connected:
        miss = []
        if g is not None:
            miss.append("Google Ads: %s" % ", ".join(g.get("missing") or []))
        if m is not None:
            miss.append("Meta: %s" % ", ".join(m.get("missing") or []))
        ctx.out.problem("The ad accounts have not been set up for the inbound team yet (%s)" % "; ".join(miss))
        return
    gb, mb, total = _budgets(st, p)
    target = float((p.get("ads") or {}).get("target_cpl") or 0)
    head, main, micro, tail = [], [], [], []
    spent_all = 0.0
    for name, part, budget in (("Google", g, gb), ("Meta", m, mb)):
        if not part:
            continue
        if not part.get("connected"):
            main.append("%s is not connected (%s)." % (name, ", ".join(part.get("missing") or [])))
            continue
        if not part.get("read"):
            continue
        y, mtd = part.get("yesterday") or {}, part.get("mtd") or {}
        word = "conversion" if name == "Google" else "lead"
        y_spend = float(y.get("cost", y.get("spend", 0)) or 0)
        y_got = float(y.get("conversions", y.get("leads", 0)) or 0)
        head.append("%s %s for %s %s%s" % (name, _money(y_spend), "%g" % y_got, word, "" if y_got == 1 else "s"))
        m_spend = float(mtd.get("cost", mtd.get("spend", 0)) or 0)
        m_got = float(mtd.get("conversions", mtd.get("leads", 0)) or 0)
        spent_all += m_spend
        main.append("%s this month: %s, %s %s%s%s%s" % (
            name, _money(m_spend), "%g" % m_got, word, "" if m_got == 1 else "s",
            (", %s a %s" % (_money(m_spend / m_got), word)) if m_got else "",
            (" (target %s)" % _money(target)) if target else ""))
        bench = _benchmark_line("google_cpl" if name == "Google" else "meta_cpl", (m_spend / m_got) if m_got else 0, p)
        if bench:
            main.append(bench)
        for camp, c in (part.get("campaigns") or [])[:3]:
            tail.append("%s yesterday, %s: %s, %s %s" % (name, camp, _money(c["cost"]), "%g" % c["conversions"], word + "s"))
        for f in _judge_platform(name, part, st, p, day, budget) + list(part.get("findings") or []):
            ctx.out.problem(f)
        ctx.out.found += len(part.get("campaigns") or [])
    if g and g.get("read"):
        main.append(bidding.google_line(google_counts(g.get("last30") or {}, ctx.now)))
    if m and m.get("read"):
        main.append(bidding.meta_line(meta_counts(m.get("last30") or {}, ctx.now, p)))
    main.append(tracking.coverage_line(coverage_30d(ctx.now)))
    staged_note = ""
    if m and m.get("micro"):
        mic = m["micro"]
        for prob in mic.get("problems") or []:
            ctx.out.problem(prob)
        waiting = {k.rsplit("|", 1)[0] for k in _staged_keys(ctx.stage.id, KIND_CHANGE) if k.startswith("meta_budget|")}
        items = []
        for r in mic.get("rows") or []:
            it = budget_item(r, day)
            ln = micro_line(r, target)
            if it is not None:
                if it["key"].rsplit("|", 1)[0] in waiting:
                    ln += " (already waiting in a batch for a person to release)"
                    it = None
                elif not ctx.live:
                    ln += " (would stage for a person to release)"
            if it is not None:
                items.append(it)
            micro.append(ln)
        if items and ctx.live:
            bid = ledger.batch_create(ctx.stage.id, KIND_CHANGE, items, 0.0)
            ctx.out.batch = bid
            ctx.out.acted += len(items)
            staged_note = " Staged %d Meta budget change%s as batch %d, for a person to release." % (
                len(items), "" if len(items) == 1 else "s", bid)
    if head:
        pace = ""
        if total and not (gb or mb):
            pace = "; this month %s of %s, %s" % (_money(spent_all), _money(total), _pace_words(_pace(spent_all, total, day), st))
            if day.day >= int(st["min_day"]):
                pc = _pace(spent_all, total, day)
                if pc is not None and pc > st["pace_high"]:
                    ctx.out.problem("The ads have spent %s of the %s monthly budget, %d%% of the pace: they will run out "
                                    "early unless the daily budgets come down" % (_money(spent_all), _money(total), round(pc * 100)))
                elif pc is not None and pc < st["pace_low"]:
                    ctx.out.problem("The ads have spent %s of the %s monthly budget, only %d%% of the pace: check for "
                                    "paused campaigns or disapproved ads" % (_money(spent_all), _money(total), round(pc * 100)))
        ctx.out.head = "Ads yesterday, %s: %s%s.%s" % (_day_name(day), "; ".join(head), pace, staged_note)
    for ln in (main + micro + tail)[:int(st["lines"])]:
        ctx.out.line(ln)


# ---------------------------------------------------------------------- searchterms
def _staged_keys(stage_id: str, kind: str) -> set[str]:
    out: set[str] = set()
    for b in ledger.batches(status="staged", stage=stage_id):
        if b.get("kind") != kind:
            continue
        for it in (ledger.batch(b["id"]) or {}).get("items") or []:
            if it.get("key"):
                out.add(it["key"])
    return out


def negative_items(terms: list[dict], existing: dict, ours: dict, customer: str, min_cost: float = 0.0,
                   staged: set | None = None) -> tuple[list[dict], Counter]:
    """The negatives worth adding, one per campaign and word, and what was held back and why."""
    staged = staged or set()
    held: Counter = Counter()
    by_term: dict[str, list] = {}
    for t in terms:
        by_term.setdefault((t.get("term") or "").lower(), []).append(t)
    items, seen = [], set()
    for s in keywords.suggest_negatives(terms, min_cost):
        neg = s["negative"]
        for t in by_term.get(s["term"].lower(), []):
            camp = str(t.get("campaign_id") or "")
            match = gads.match_for(neg, s["term"])
            key = "%s|%s|%s" % (camp, neg.lower(), match)
            if key in seen:
                continue
            seen.add(key)
            if key in staged:
                held["already staged in a batch waiting for release"] += 1
                continue
            if (neg.lower(), match) in existing.get(camp, set()):
                held["already a negative on that campaign"] += 1
                continue
            blocked = next((kw for kw in ours.get(camp, []) if gads.blocks(neg, match, kw)), "")
            if blocked:
                held["would block a keyword the campaign bids on"] += 1
                continue
            items.append({"key": key, "platform": "google", "action": "add_negative", "customer_id": customer,
                          "campaign_id": camp, "campaign": t.get("campaign", ""), "text": neg, "match_type": match,
                          "term": s["term"], "why": s["why"], "cost": round(float(t.get("cost") or 0), 2),
                          "clicks": int(t.get("clicks") or 0)})
    items.sort(key=lambda it: -it["cost"])
    return items, held


def run_searchterms(ctx) -> None:
    st = terms_settings(ctx.stage)
    p = _profile()
    ads = gads.client(p)
    if not ads.ready():
        ctx.out.problem("Google Ads has not been set up for the inbound team, so the search terms cannot be read "
                        "(missing: %s)" % ", ".join(ads.missing()))
        return
    end = _yesterday(ctx)
    start = end - timedelta(days=int(st["days"]) - 1)
    try:
        terms = gads.search_terms(ads, start.isoformat(), end.isoformat())
        existing = gads.existing_negatives(ads)
        ours = gads.positive_keywords(ads)
    except gads.AdsError as exc:
        ctx.out.problem("could not read the Google search terms (%s)" % str(exc)[:200])
        return
    items, held = negative_items(terms, existing, ours, ads.customer, float(st["min_cost"]),
                                 _staged_keys(ctx.stage.id, KIND_CHANGE))
    for why, n in held.items():
        ctx.out.tally["not staged: %s" % why] += n
    cap = int(st["max_items"])
    if len(items) > cap:
        ctx.out.tally["left for next week: past the %d a week cap" % cap] += len(items) - cap
        items = items[:cap]
    ctx.out.found = len(terms)
    if not items:
        return                               # a clean week: nothing to say
    wasted = sum(it["cost"] for it in items)
    if ctx.live:
        bid = ledger.batch_create(ctx.stage.id, KIND_CHANGE, items, 0.0)
        ctx.out.batch = bid
        ctx.out.acted = len(items)
        ctx.out.head = ("Staged %d negative keyword%s as batch %d, for a person to release: %s went to searches "
                        "they would stop in the last %d days." % (len(items), "" if len(items) == 1 else "s", bid,
                                                                  _money(wasted), int(st["days"])))
    else:
        ctx.out.head = ("Would stage %d negative keyword%s: %s went to searches they would stop in the last %d days."
                        % (len(items), "" if len(items) == 1 else "s", _money(wasted), int(st["days"])))
    for it in items[:int(st["lines"])]:
        ctx.out.line("'%s' (%s) in %s: '%s' cost %s, %s" % (it["text"], it["match_type"].lower(), it["campaign"],
                                                            it["term"], _money(it["cost"]), it["why"]))


# ---------------------------------------------------------------------- conversions: building them
def _lead_body(lead_id: int) -> dict:
    """The lead as it was received (click ids, email, phone, consent). Uses history.lead_body when the store
    has it, else reads the row itself."""
    fn = getattr(history, "lead_body", None)
    if callable(fn):
        return fn(int(lead_id)) or {}
    rows = history._run("SELECT body FROM leads WHERE id = ?", (int(lead_id),))
    try:
        return json.loads(rows[0]["body"] or "{}") if rows else {}
    except ValueError:
        return {}


def _status(rec: dict) -> str:
    s = (rec or {}).get("status")
    if isinstance(s, dict):
        s = s.get("value") or s.get("title") or ""
    return str(s or "").strip().lower()


def stage_of(status: str, st: dict) -> tuple[str, int]:
    """(stage, rank) a status puts a record at: the latest stage wins (closed beats contract beats offer beats
    appointment beats qualified); ("", 0) otherwise."""
    s = (status or "").strip().lower()
    for stage in reversed(STAGES):
        if s and s in {str(x).strip().lower() for x in (st.get("%s_statuses" % stage) or [])}:
            return stage, STAGE_RANK[stage]
    return "", 0


def stage_value(stage: str, st: dict, p: dict) -> float:
    """The value a stage carries: a figure the stage's values name, else the fee times the stage's close rate
    (inbound.bidding.stage_values from the profile's ads.average_fee and ads.stage_close_rates)."""
    try:
        named = float((st.get("values") or {}).get(stage) or 0)
    except (TypeError, ValueError):
        named = 0.0
    if named > 0:
        return round(named, 2)
    ads = p.get("ads") or {}
    return float(bidding.stage_values(ads.get("average_fee") or 0, ads.get("stage_close_rates")).get(stage, 0.0))


def _stage_time(record_uuid: str, st: dict, stage: str, now: datetime) -> datetime:
    """When the record's status changed to this stage, from the brain's copy of the account log; now when the
    copy does not hold it (an upload needs a moment after the click, never one in the future)."""
    try:
        lg = LOG
        if lg is None:
            from . import activity as lg
        want = {str(x).strip().lower() for x in st.get("%s_statuses" % stage) or []}
        hits = [e["when"] for e in lg.events("property.status.updated", resource=record_uuid,
                                             since=now - timedelta(days=120), until=now)
                if str((e.get("data") or {}).get("to") or "").strip().lower() in want]
        if hits:
            w = hits[-1]
            return w if w.tzinfo else w.replace(tzinfo=timezone.utc)
    except Exception:  # noqa: BLE001  (no log copy on this box: the time we noticed stands)
        pass
    return now


def _platforms(st: dict) -> list[str]:
    return [x for x in st.get("platforms") or [] if x in ("google", "meta")]


def _targets(lead: dict, body: dict, platforms: list) -> list[str]:
    """Which platforms a lead's stages go back to: Google when it came from a Google ad (its channel or a click
    id), Meta when it came from a Meta ad (its channel or a lead ad)."""
    attr = body.get("attribution") or {}
    out = []
    if "google" in platforms and (lead.get("channel") == "google_ads" or attr.get("gclid") or attr.get("gbraid")
                                  or attr.get("wbraid")):
        out.append("google")
    if "meta" in platforms and (lead.get("channel") == "meta" or body.get("source_form") in ("meta_lead_ad", "facebook_lead_ad")):
        out.append("meta")
    return out


def _received(lead: dict) -> datetime | None:
    try:
        return datetime.strptime(str(lead.get("received_at") or ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _meta_lead_id(body: dict) -> str:
    """A Meta lead ad's own id, only when it reads like one (15 to 17 digits): a form tool's lead number is not."""
    attr = body.get("attribution") or {}
    raw = body.get("external_id") if body.get("source_form") in ("meta_lead_ad", "facebook_lead_ad") else ""
    for v in (raw, attr.get("lead_id")):
        d = re.sub(r"[^0-9]", "", str(v or ""))
        if 15 <= len(d) <= 17:
            return d
    return ""


def _meta_user(lead: dict, body: dict) -> dict:
    attr = body.get("attribution") or {}
    fbc = attr.get("fbc") or meta.fbc_from(attr.get("fbclid") or "", _received(lead))
    return meta.user_data(lead_id=_meta_lead_id(body), email=body.get("email") or "", phone=body.get("phone") or "",
                          first=body.get("first_name") or "", last=body.get("last_name") or "",
                          external_id=lead.get("record_uuid") or body.get("record_uuid") or "", fbc=fbc,
                          fbp=attr.get("fbp") or "", city=body.get("city") or "", state=body.get("state") or "",
                          zip=body.get("zip") or "", country="us")


def conversion_item(platform: str, lead: dict, body: dict, stage: str, when: datetime, st: dict, p: dict,
                    customer: str = "", dataset: str = "", now: datetime | None = None,
                    login: str = "") -> tuple[dict | None, str]:
    """One conversion for a stage, or (None, why not). Identifiers are hashed here, so a batch never holds a
    plain email or phone."""
    attr = body.get("attribution") or {}
    consent = tracking.ad_consent(body)
    base = {"key": "%s|%s|%s" % (platform, lead["id"], stage), "platform": platform, "lead_id": int(lead["id"]),
            "record_uuid": lead.get("record_uuid") or "", "stage": stage, "rank": STAGE_RANK[stage],
            "when": when.isoformat(timespec="seconds"), "value": round(stage_value(stage, st, p), 2),
            "currency": st.get("currency") or "USD", "consent": consent}
    if platform == "google":
        action = gads.action_name(customer, (st.get("google_actions") or {}).get(stage))
        if not action:
            return None, "the Google conversion action for %s is not named (set google_actions on the stage)" % stage
        he, hp = gads.hash_email(body.get("email") or ""), gads.hash_phone(body.get("phone") or "")
        ids = {k: str(attr.get(k)) for k in ("gclid", "gbraid", "wbraid") if attr.get(k)}
        if not ids and not (he or hp):
            return None, "no click id and no email or phone to match the lead on"
        got = _received(lead)
        if not ids and got and ((now or datetime.now(timezone.utc)) - got).days > ECL_MAX_AGE_DAYS:
            # Matched on a hashed email or phone alone (enhanced conversions for leads), Google takes a
            # conversion only within 63 days of the lead; past that it would be sent and dropped.
            return None, "older than the %d days Google matches a lead without a click id" % ECL_MAX_AGE_DAYS
        source = "PHONE" if body.get("source_form") == "call_tracking" else "WEB"
        return dict(base, customer_id=customer, login_customer_id=login or "", conversion_action=action,
                    order_id="sift-%s-%s" % (lead["id"], stage), source=source, hashed_email=he, hashed_phone=hp,
                    **ids), ""
    if not dataset:
        return None, "the Meta dataset is not named (set meta_dataset on the stage, or ads.meta_pixel_id in the profile)"
    age = ((now or datetime.now(timezone.utc)) - when).total_seconds() / 86400.0
    if age > float(st.get("meta_max_age_days") or 7):
        return None, "older than the %d days Meta takes a CRM event for" % int(st.get("meta_max_age_days") or 7)
    user = _meta_user(lead, body)
    if not any(k in user for k in ("lead_id", "em", "ph")):
        return None, "no lead ad id and no email or phone to match the lead on"
    name = (st.get("event_names") or {}).get(stage) or CONV["event_names"][stage]
    return dict(base, kind="crm", dataset_id=re.sub(r"[^0-9]", "", str(dataset)), event_name=name,
                event_id=meta.event_id_for("sift-%s" % lead["id"], stage), user_data=user), ""


def lead_item(lead: dict, body: dict, dataset: str, st: dict, now: datetime | None = None) -> tuple[dict | None, str]:
    """Meta's Lead for one clean lead, or (None, why not): a website event for a site form (the page's own
    event_id, address and browser, so a browser Lead with the same id is deduped) or a CRM event for a lead
    ad (its lead id). The IP and the user agent stay in the lead body and are read at send time."""
    now = now or datetime.now(timezone.utc)
    q = body.get("quality") if isinstance(body.get("quality"), dict) else None
    if q is None:
        return None, "the lead was not checked for junk"
    if q.get("junk"):
        return None, "the lead failed the junk checks"
    if tracking.ad_consent(body) == "denied":
        return None, "the person declined ad data use"
    if not dataset:
        return None, "the Meta dataset is not named (set meta_dataset on the stage, or ads.meta_pixel_id in the profile)"
    when = _received(lead) or now
    if (now - when).total_seconds() / 86400.0 > float(st.get("meta_max_age_days") or 7):
        return None, "older than the %d days Meta takes an event for" % int(st.get("meta_max_age_days") or 7)
    attr = body.get("attribution") or {}
    src = str(body.get("source_form") or "")
    user = _meta_user(lead, body)
    base = {"key": "meta|%s|%s" % (lead["id"], LEAD_STAGE), "platform": "meta", "lead_id": int(lead["id"]),
            "record_uuid": lead.get("record_uuid") or "", "stage": LEAD_STAGE, "rank": 0,
            "when": when.isoformat(timespec="seconds"), "value": 0.0, "currency": st.get("currency") or "USD",
            "consent": tracking.ad_consent(body), "dataset_id": re.sub(r"[^0-9]", "", str(dataset)), "event_name": LEAD_EVENT}
    if src in ("meta_lead_ad", "facebook_lead_ad"):
        if not any(k in user for k in ("lead_id", "em", "ph")):
            return None, "no lead ad id and no email or phone to match the lead on"
        return dict(base, kind="crm", event_id=meta.event_id_for("sift-%s" % lead["id"], LEAD_STAGE), user_data=user), ""
    if src != "website":
        return None, "only a site form or a Meta lead ad sends Meta a Lead"
    url = str(attr.get("landing_url") or attr.get("page_url") or (body.get("consent") or {}).get("page") or "")
    if not attr.get("client_user_agent"):
        return None, "the page sent no browser user agent (the tracking script is not on the form's page)"
    if not url:
        return None, "no page address came with the form"
    if not any(k in user for k in ("em", "ph", "fbc", "fbp")):
        return None, "no email, phone or Meta cookie to match the lead on"
    eid = str(attr.get("event_id") or "")[:100] or meta.event_id_for("sift-%s" % lead["id"], LEAD_STAGE)
    return dict(base, kind="website", event_source_url=url[:1000], event_id=eid, user_data=user), ""


def _readiness(platforms: list, st: dict, p: dict, ads=None, graph=None) -> tuple:
    """(ads, graph, what stops Google, what stops Meta) for this run. Google on the Data Manager path needs the
    ads account id and the sign-in, never the developer token; on the Google Ads API path it needs that too."""
    if "google" in platforms:
        ads = ads or gads.client(p)
        g_missing = gads.upload_missing(ads, gads.upload_mode(st.get("google_upload")))
    else:
        ads, g_missing = None, []
    if "meta" in platforms:
        graph = graph or meta.client()
        m_missing = list(graph.missing()) if not graph.ready() else []
    else:
        graph, m_missing = None, []
    return ads, graph, g_missing, m_missing


def _stage_items(lead: dict, body: dict, stage: str, rank: int, st: dict, p: dict, now: datetime, *, ads, g_missing,
                 m_missing, dataset: str, staged: set, reached: datetime | None = None) -> tuple[list, Counter, list]:
    """Every conversion one lead owes for the stage its record reached: each platform it came from, each stage
    between what was sent and this one (a stage with no statuses, offer by default, is skipped)."""
    items: list = []
    held: Counter = Counter()
    setup: list = []
    targets = _targets(lead, body, _platforms(st))
    if not targets:
        return items, held, setup
    if tracking.ad_consent(body) == "denied":
        held["the person declined ad data use"] += 1
        return items, held, setup
    when = None
    for t in targets:
        if t == "google" and g_missing:
            setup.append("Google is not connected for conversions, so they wait (missing: %s)" % ", ".join(g_missing))
            continue
        if t == "meta" and m_missing:
            setup.append("Meta is not connected for CRM events, so they wait (missing: %s)" % ", ".join(m_missing))
            continue
        sent = _sent_rank(t, lead["id"])
        for s in STAGES:
            r = STAGE_RANK[s]
            if r <= sent or r > rank or not st.get("%s_statuses" % s):
                continue
            key = "%s|%s|%s" % (t, lead["id"], s)
            if key in staged:
                held["already staged in a batch waiting for release"] += 1
                continue
            if when is None:
                # One moment for every stage the record passed since it was last sent: the change to the stage
                # it is at now, read from the log copy (the earlier stages were on the way there).
                when = reached or _stage_time(lead.get("record_uuid") or "", st, stage, now)
            item, why = conversion_item(t, lead, body, s, when, st, p, customer=getattr(ads, "customer", "") if ads else "",
                                        dataset=dataset, now=now, login=getattr(ads, "login", "") if ads else "")
            if item is None:
                if "is not named" in why:
                    setup.append(why)
                else:
                    held[why] += 1
                continue
            items.append(item)
    return items, held, setup


def _dataset(st: dict, p: dict) -> str:
    return str(st.get("meta_dataset") or (p.get("ads") or {}).get("meta_pixel_id") or "")


def _staged_conv(stage_id: str = CONV_STAGE) -> set[str]:
    return _staged_keys(stage_id, KIND_CONV)


def _inbound_leads(now: datetime, st: dict) -> dict[str, dict]:
    """record uuid -> the newest inbound lead tied to it in the lookback (repeats and tests left out)."""
    since = (now - timedelta(days=int(st.get("lookback_days") or 90))).strftime("%Y-%m-%dT%H:%M:%SZ")
    out: dict[str, dict] = {}
    for l in history.leads_since(since):
        if l.get("record_uuid") and str(l.get("status") or "") not in SKIP_STATUSES:
            out[str(l["record_uuid"])] = l
    return out


# ---------------------------------------------------------------------- conversions: sending them
def _remember_request(request_id: str, items: list, now: datetime) -> None:
    history.kv_set(DM_REQ + request_id, json.dumps({"at": _stamp(now), "items": [
        {"key": it.get("key"), "platform": it.get("platform"), "lead_id": it.get("lead_id"), "stage": it.get("stage"),
         "rank": it.get("rank")} for it in items]}))


def _dm_error(error: str, reason: str, now: datetime) -> None:
    history.kv_set(DM_LAST_ERROR, json.dumps({"at": _stamp(now), "error": str(error)[:400], "reason": reason or "",
                                              "fix": datamanager.fix_for(reason or "")}))


def _clean_ip(raw) -> str:
    try:
        ip = ipaddress.ip_address(str(raw or "").strip())
    except ValueError:
        return ""
    return "" if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified) else str(ip)


def _meta_event(it: dict, st: dict, now: datetime) -> tuple[dict | None, str]:
    """The Conversions API event for a staged Meta item: a website Lead reads the browser's IP and user agent
    from the lead body at this moment (they are never in a batch), a CRM event goes as staged."""
    when = _iso(it.get("when")) or now
    days = float(st.get("meta_max_age_days") or 7)
    if (now - when).total_seconds() / 86400.0 > days:
        return None, "older than the %d days Meta takes an event for" % int(days)
    if it.get("kind") == "website":
        body = _lead_body(it["lead_id"])
        attr = body.get("attribution") or {}
        ua = str(attr.get("client_user_agent") or "")
        if not ua:
            return None, "the page sent no browser user agent"
        ip = _clean_ip(attr.get("client_ip")) or _clean_ip((body.get("consent") or {}).get("ip"))
        return meta.website_event(it.get("event_name") or LEAD_EVENT, when, it.get("user_data") or {},
                                  event_id=it.get("event_id") or "", event_source_url=it.get("event_source_url") or "",
                                  client_ip=ip, client_user_agent=ua), ""
    return meta.crm_event(it.get("event_name") or "", when, it.get("user_data") or {}, event_id=it.get("event_id") or "",
                          value=it.get("value") or None, currency=it.get("currency") or "USD"), ""


def _upload_items(items: list, *, st: dict, p: dict, ads=None, graph=None, dm=None, now: datetime | None = None) -> dict:
    """The one way conversions leave: a person's release and auto_release both come here. Google through
    gads.upload_conversions (Data Manager by default: each request id is kept and its status read later),
    Meta through the Conversions API. Marks what went. {"sent", "held", "problems", "google", "meta"}."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    sent: list = []
    held: Counter = Counter()
    problems: list = []
    g_items = [it for it in items if it.get("platform") == "google"]
    m_items = [it for it in items if it.get("platform") == "meta"]
    if g_items:
        ads = ads or gads.client(p)
        mode = gads.upload_mode(st.get("google_upload"))
        dmc = dm
        if mode == "data_manager" and dmc is None:
            dmc = datamanager.client(getattr(ads, "google", None))
        missing = gads.upload_missing(ads, mode, dm=dmc)
        if missing:
            held["Google is not connected for conversions (missing: %s)" % ", ".join(missing)] += len(g_items)
        else:
            res = gads.upload_conversions(g_items, mode=mode, ads=ads, dm=dmc, profile=p)
            bad = {r["index"]: r["why"] for r in res.get("rejected") or []}
            ok = []
            for i, it in enumerate(g_items):
                if i in bad:
                    held["Google refused it: %s" % str(bad[i])[:80]] += 1
                else:
                    ok.append(it)
            sent += ok
            problems += list(res.get("lines") or [])[:3]
            if mode == "data_manager":
                for req in res.get("requests") or []:
                    if req.get("request_id"):
                        _remember_request(req["request_id"], [g_items[i] for i in req.get("indexes") or []
                                                              if 0 <= i < len(g_items)], now)
                if res.get("error"):
                    _dm_error(res["error"], res.get("reason") or "", now)
                elif res.get("requests"):
                    history.kv_set(DM_LAST_OK, _stamp(now))
                    history.kv_del(DM_LAST_ERROR)      # fixed: the doctor stops showing an old refusal
            for it in ok:
                history.kv_set(UPLOAD_MARK + "%s:%s" % (it["lead_id"], it["stage"]), _stamp(now))
    if m_items:
        graph = graph or meta.client()
        if not graph.ready():
            held["Meta is not connected (missing: META_ACCESS_TOKEN)"] += len(m_items)
        else:
            by_ds: dict[str, list] = {}
            for it in m_items:
                ev, why = _meta_event(it, st, now)
                if ev is None:
                    held[why] += 1
                    continue
                by_ds.setdefault(str(it.get("dataset_id") or ""), []).append((it, ev))
            for ds, pairs in by_ds.items():
                try:
                    res = meta.send_crm_events(ds, [ev for _, ev in pairs], graph=graph)
                except meta.MetaError as exc:
                    held["Meta refused the events"] += len(pairs)
                    problems.append("Meta refused the events (%s)" % str(exc)[:200])
                    continue
                if int(res.get("received") or 0) >= len(pairs):
                    sent += [it for it, _ in pairs]
                else:
                    # Which ones Meta kept is not said, so none is marked sent: each event carries its own id,
                    # and Meta drops a second copy of an id it already has, so sending them again is safe.
                    held["Meta received %d of %d" % (int(res.get("received") or 0), len(pairs))] += len(pairs)
                    problems.append("Meta received %d of %d events; release them again to resend the rest"
                                    % (int(res.get("received") or 0), len(pairs)))
    for it in sent:
        if it.get("stage") == LEAD_STAGE:
            history.kv_set(LEAD_MARK + str(it["lead_id"]), _stamp(now))
        else:
            _mark_sent(it["platform"], it["lead_id"], int(it["rank"]))
    g_ok = sum(1 for it in sent if it.get("platform") == "google")
    return {"sent": sent, "held": held, "problems": problems, "google": g_ok, "meta": len(sent) - g_ok}


def _unmark(affected: list) -> int:
    """Conversions Google refused for a reason that clears on its own: lower the sent mark so a later run sends
    them again (the same transaction id restates, never doubles)."""
    lowest: dict = {}
    for it in affected:
        if it.get("platform") != "google" or not it.get("rank"):
            continue
        lid = it.get("lead_id")
        lowest[lid] = min(lowest.get(lid, 99), int(it["rank"]))
        history.kv_del(UPLOAD_MARK + "%s:%s" % (lid, it.get("stage")))
    for lid, r in lowest.items():
        if _sent_rank("google", lid) >= r:
            history.kv_set(SENT_MARK % ("google", lid), str(max(0, r - 1)))
    return len(lowest)


def check_requests(now: datetime, *, dm=None, limit: int = DM_CHECKS_PER_RUN) -> dict:
    """What Google did with each Data Manager request 30 minutes or more old: a success is forgotten, a refusal
    is said in plain words (and one that clears on its own goes again), a request still processing a day later
    is a problem. Reads only. {"checked", "problems", "retry"}."""
    now = now.astimezone(timezone.utc)
    out = {"checked": 0, "problems": [], "retry": 0}
    client = None
    for row in history.kv_items(DM_REQ, limit=200):
        if out["checked"] >= limit:
            break
        key = str(row.get("key") or "")
        try:
            rec = json.loads(row.get("value") or "{}")
        except ValueError:
            history.kv_del(key)
            continue
        at = _iso(rec.get("at"))
        if at is None:
            history.kv_del(key)
            continue
        age = now - at
        if age < timedelta(minutes=datamanager.CHECK_AFTER_MINUTES):
            continue
        rid = key[len(DM_REQ):]
        if client is None:
            client = dm or datamanager.client()
        try:
            stt = datamanager.request_status(rid, client=client)
        except datamanager.DataManagerError as exc:
            _dm_error(str(exc), exc.reason, now)
            out["problems"].append("could not read what Google did with the conversions sent %s (%s)"
                                   % (at.strftime("%b %d"), str(exc)[:200]))
            break
        out["checked"] += 1
        items = rec.get("items") or []
        status = stt.get("status") or "UNKNOWN"
        if status == "SUCCESS":
            history.kv_del(key)
            continue
        if status in ("PROCESSING", "UNKNOWN"):
            if age > timedelta(hours=DM_STUCK_HOURS):
                out["problems"].append("Google has not finished %d conversion%s sent %s, a day later (request %s): "
                                       "check the conversion actions in Google Ads" % (
                                           len(items), "" if len(items) == 1 else "s", at.strftime("%b %d"), rid[:24]))
                if status == "UNKNOWN" and age > timedelta(days=7):
                    history.kv_del(key)
            continue
        for e in stt.get("errors") or []:
            affected = [items[i] for i in e.get("indexes") or [] if 0 <= i < len(items)] or (items if status == "FAILED" else [])
            n = int(e.get("count") or len(affected))
            out["problems"].append("Google refused %d conversion%s: %s" % (n, "" if n == 1 else "s", e.get("why") or "no reason given"))
            if e.get("retry"):
                out["retry"] += _unmark(affected or items)
        if status == "FAILED" and not stt.get("errors"):
            out["problems"].append("Google refused the %d conversion%s sent %s and gave no reason" % (
                len(items), "" if len(items) == 1 else "s", at.strftime("%b %d")))
        history.kv_del(key)
    return out


def _say_items(items: list) -> str:
    g_n = sum(1 for it in items if it["platform"] == "google")
    lead_n = sum(1 for it in items if it["platform"] == "meta" and it.get("stage") == LEAD_STAGE)
    m_n = len(items) - g_n - lead_n
    return ", ".join(x for x in (("%d Google conversion%s" % (g_n, "" if g_n == 1 else "s")) if g_n else "",
                                 ("%d Meta CRM event%s" % (m_n, "" if m_n == 1 else "s")) if m_n else "",
                                 ("%d Meta Lead event%s" % (lead_n, "" if lead_n == 1 else "s")) if lead_n else "") if x)


def _item_line(it: dict) -> str:
    where = "Google" if it["platform"] == "google" else "Meta"
    return "lead %s: %s to %s (consent %s)" % (it["lead_id"], "the Lead" if it.get("stage") == LEAD_STAGE else it["stage"],
                                               where, it.get("consent") or "unknown")


def _send_or_stage(ctx, items: list, st: dict, p: dict, stage_id: str, what_for: str, auto: bool) -> None:
    """The end of a conversions run: sent at once (auto_release on a live stage), staged for a person (live),
    or said (plan)."""
    what = _say_items(items)
    if auto:
        res = _upload_items(items, st=st, p=p, now=ctx.now)
        n = len(res["sent"])
        ctx.out.acted += n
        for why, k in res["held"].items():
            ctx.out.tally["not sent: %s" % why] += k
        for prob in res["problems"]:
            ctx.out.problem(prob)
        ctx.out.head = ("Sent %d of %s at once (auto release is on): %s." % (n, what, what_for)) if n else \
            ("Tried to send %s, and none went: %s." % (what, "; ".join(sorted(res["held"]))[:300] or "no reason given"))
    elif ctx.live:
        bid = ledger.batch_create(stage_id, KIND_CONV, items, 0.0)
        ctx.out.batch = bid
        ctx.out.acted += len(items)
        ctx.out.head = "Staged %s as batch %d, for a person to release: %s." % (what, bid, what_for)
    else:
        ctx.out.head = "Would stage %s: %s." % (what, what_for)
    for it in items[:int(st.get("lines") or 8)]:
        ctx.out.line(_item_line(it))


def _lead_items(leads: list, dataset: str, st: dict, staged: set, now: datetime, held: Counter, setup: list) -> list:
    """Meta's Lead for each clean lead of the last 7 days that has not had it: the safety net behind intake."""
    out = []
    since = (now - timedelta(days=float(st.get("meta_max_age_days") or 7))).strftime("%Y-%m-%dT%H:%M:%SZ")
    for lead in leads:
        if str(lead.get("received_at") or "") < since or str(lead.get("status") or "") in SKIP_STATUSES:
            continue
        if str(lead.get("source") or "") not in ("website", "meta_lead_ad", "facebook_lead_ad"):
            continue
        if _lead_sent(lead["id"]) or "meta|%s|%s" % (lead["id"], LEAD_STAGE) in staged:
            continue
        body = _lead_body(lead["id"])
        item, why = lead_item(lead, body, dataset, st, now)
        if item is None:
            if "is not named" in why:
                setup.append(why)
            elif why not in ("the lead was not checked for junk",):
                held["Meta Lead: %s" % why] += 1
            continue
        out.append(item)
    return out


def run_adconversions(ctx) -> None:
    st = conv_settings(ctx.stage)
    p = _profile()
    for prob in check_requests(ctx.now)["problems"]:
        ctx.out.problem(prob)
    platforms = _platforms(st)
    if not platforms:
        return
    since = (ctx.now - timedelta(days=int(st["lookback_days"]))).strftime("%Y-%m-%dT%H:%M:%SZ")
    leads = history.leads_since(since)
    if not leads:
        return                               # no inbound lead yet: nothing to send back
    ads, graph, g_missing, m_missing = _readiness(platforms, st, p)
    dataset = _dataset(st, p)
    staged = _staged_conv(ctx.stage.id)
    items: list = []
    held: Counter = Counter()
    setup: list = []
    if "meta" in platforms and not m_missing:
        items += _lead_items(leads, dataset, st, staged, ctx.now, held, setup)
    reads = waiting = 0
    for lead in leads:
        if not lead.get("record_uuid") or str(lead.get("status") or "") in SKIP_STATUSES:
            continue
        body = _lead_body(lead["id"])
        targets = _targets(lead, body, platforms)
        if not targets or all(_sent_rank(t, lead["id"]) >= STAGE_RANK["closed"] for t in targets):
            continue
        if tracking.ad_consent(body) == "denied":
            held["the person declined ad data use"] += 1
            continue
        if reads >= int(st["max_records"]):
            waiting += 1
            continue
        try:
            rec = ctx.crm.record(lead["record_uuid"])
        except Exception as exc:  # noqa: BLE001
            ctx.out.problem("could not read the record for an inbound lead (%s)" % str(exc)[:120])
            continue
        reads += 1
        stage, rank = stage_of(_status(rec), st)
        if not rank:
            continue
        _mark_stage(lead["id"], rank)
        got, h, s = _stage_items(lead, body, stage, rank, st, p, ctx.now, ads=ads, g_missing=g_missing,
                                 m_missing=m_missing, dataset=dataset, staged=staged)
        items += got
        held.update(h)
        setup += s
    for s in dict.fromkeys(setup):
        ctx.out.problem(s)
    for why, n in held.items():
        ctx.out.tally["not sent: %s" % why] += n
    if waiting:
        ctx.out.tally["left for the next run: past the %d record reads a run" % int(st["max_records"])] += waiting
    ctx.out.found = reads
    if not items:
        return
    _send_or_stage(ctx, items, st, p, ctx.stage.id, "inbound leads that reached a stage, and the Lead for new clean ones",
                   ctx.live and st["auto_release"] is True)


# ---------------------------------------------------------------------- real time: one record, now
def _policy(pol=None):
    if pol is not None:
        return pol
    if POLICY is not None:
        return POLICY
    from . import policy as policy_mod
    return policy_mod.load()


def _conv_stage(pol=None):
    try:
        return (getattr(_policy(pol), "stages", None) or {}).get(CONV_STAGE)
    except Exception:  # noqa: BLE001  (a playbook that does not load: nothing is live)
        return None


def conv_live(pol=None) -> bool:
    """The conversions stage is live in the playbook and may act on this box."""
    st_obj = _conv_stage(pol)
    return st_obj is not None and st_obj.mode == "live" and config.stage_live("free", CONV_STAGE)


def auto_release_on(pol=None) -> bool:
    """Conversions go up without a person only when the stage inbound_ad_conversions is live, its auto_release
    is true, and the box lets a free stage act (config.stage_live)."""
    st_obj = _conv_stage(pol)
    return conv_live(pol) and conv_settings(st_obj)["auto_release"] is True


def _crm_client(crm=None):
    if crm is not None:
        return crm
    if CRM is not None:
        return CRM
    from .crm import CRM as Client
    return Client()


def fire_for_record(record_uuid, *, now=None, live=None, crm=None, status=None, dry=False, pol=None, lead=None,
                    reached=None) -> dict:
    """One record's conversions, right away. The DataSift sequence webhook (workflow ad_conversion_now) and the
    quarter-hourly stage both come here.

    live True sends at once; False keeps the record for the next scheduled run (and says so); None decides by
    the rule (auto_release_on). dry builds the items and returns them, sending and keeping nothing (the
    quarter-hourly stage stages a run's items in one batch). status is the record's new status when the caller
    knows it (an event from the log copy); otherwise the record is read.

    Returns {"status": sent | staged | pending | built | nothing | not_inbound | held | failed, "lead_id",
    "stage", "items", "held", "setup", "problems", "line"}."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    out: dict = {"record_uuid": str(record_uuid or ""), "status": "", "lead_id": 0, "stage": "", "items": [],
                 "held": {}, "setup": [], "problems": [], "line": ""}
    uuid = str(record_uuid or "").strip()
    if not uuid:
        out.update(status="nothing", line="no record was named")
        return out
    st_obj = _conv_stage(pol)
    st = conv_settings(st_obj) if st_obj is not None else dict(CONV)
    lead = lead or _inbound_leads(now, st).get(uuid)
    if not lead:
        out.update(status="not_inbound", line="that record is not an inbound lead from the last %d days, so nothing "
                                              "goes to the ads" % int(st.get("lookback_days") or 90))
        return out
    out["lead_id"] = int(lead["id"])
    if status is None:
        try:
            status = _status(_crm_client(crm).record(uuid))
        except Exception as exc:  # noqa: BLE001
            out.update(status="failed", problems=["could not read the record (%s)" % str(exc)[:160]],
                       line="could not read the record, so the next scheduled run takes it")
            return out
    stage, rank = stage_of(status, st)
    if not rank:
        out.update(status="nothing", line="lead %d's record reads %s, not a stage the ads hear about" % (
            lead["id"], status or "no status"))
        return out
    _mark_stage(lead["id"], rank)
    out["stage"] = stage
    if live is None and not dry:
        live = auto_release_on(pol)
    if not dry and not live:
        history.kv_set(PENDING + uuid, _stamp(now))
        out.update(status="pending", line="lead %d reached %s; the next scheduled conversions run stages it for a "
                                          "person to release" % (lead["id"], stage))
        return out
    p = _profile()
    platforms = _platforms(st)
    ads, graph, g_missing, m_missing = _readiness(platforms, st, p)
    body = _lead_body(lead["id"])
    items, held, setup = _stage_items(lead, body, stage, rank, st, p, now, ads=ads, g_missing=g_missing,
                                      m_missing=m_missing, dataset=_dataset(st, p), staged=_staged_conv(CONV_STAGE),
                                      reached=_iso(reached) if reached else None)
    out.update(items=items, held=dict(held), setup=list(dict.fromkeys(setup)))
    if dry:
        out["status"] = "built"
        return out
    if not items:
        out.update(status="nothing", line="lead %d reached %s and there is nothing new to send (sent before, or waiting "
                                          "in a batch)" % (lead["id"], stage))
        return out
    res = _upload_items(items, st=st, p=p, ads=ads, graph=graph, now=now)
    out["held"] = dict(Counter(out["held"]) + res["held"])
    out["problems"] += res["problems"]
    n = len(res["sent"])
    out["status"] = "sent" if n else "held"
    out["line"] = ("lead %d reached %s: sent %s at once" % (lead["id"], stage, _say_items(res["sent"]))) if n else \
        ("lead %d reached %s, and nothing went: %s" % (lead["id"], stage, "; ".join(sorted(res["held"]))[:240] or "no reason given"))
    return out


def lead_event(lead: dict, lead_id: int, *, record_uuid: str = "", live: bool = False, pol=None, profile=None,
               now: datetime | None = None) -> dict:
    """Meta's server-side Lead for a lead intake just took in (only a clean one). Staged for a person, or sent at
    once when the conversions stage is live with auto_release on; on a dry intake, the plan line. Returns
    {"line"} or {"problem"}; {} when there is nothing to say (no Meta dataset, the stage not live, the lead not
    eligible: the daily stage says what is missing)."""
    st_obj = _conv_stage(pol)
    if st_obj is None:
        return {}
    st = conv_settings(st_obj)
    if "meta" not in _platforms(st):
        return {}
    p = profile if profile is not None else _profile()
    dataset = _dataset(st, p)
    if not dataset or not lead_id:
        return {}
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    row = {"id": int(lead_id), "received_at": lead.get("received_at") or "", "record_uuid": record_uuid or ""}
    item, _why = lead_item(row, lead, dataset, st, now)
    if item is None or _lead_sent(lead_id) or item["key"] in _staged_conv(CONV_STAGE):
        return {}
    if not conv_live(pol):
        return {}
    auto = st["auto_release"] is True
    # Without auto release a person releases every conversion. A one-item batch per lead would ask for one
    # release per lead, so the Lead waits for the daily run (_lead_items, inside Meta's 7 days), which puts the
    # day's Leads and stages in one batch.
    later = "Meta's server-side Lead event goes in the next daily conversions batch, for a person to release"
    if not live:
        return {"line": "send Meta's server-side Lead event at once (auto release is on)" if auto else later}
    if auto:
        res = _upload_items([item], st=st, p=p, now=now)
        if res["sent"]:
            return {"line": "Meta's server-side Lead event sent"}
        return {"problem": "Meta's Lead event did not go: %s" % ("; ".join(sorted(res["held"])) or "no reason given")}
    return {"line": later}


# ---------------------------------------------------------------------- adconvnow (quarter-hourly)
def _log():
    if LOG is not None:
        return LOG
    from . import activity
    return activity


def run_adconvnow(ctx) -> None:
    """Status changes since the last run, read from the brain's copy of the account log, and the records the
    DataSift webhook named, turned into conversions with the conversions stage's own settings."""
    fs = fast_settings(ctx.stage)
    conv_id = str(fs["conversions_stage"] or CONV_STAGE)
    st_obj = (getattr(ctx.policy, "stages", None) or {}).get(conv_id)
    if st_obj is None:
        ctx.out.problem("stage %s reads its settings from stage %s, which is not in the playbook" % (ctx.stage.id, conv_id))
        return
    st = dict(conv_settings(st_obj), lookback_days=fs["lookback_days"])
    for prob in check_requests(ctx.now)["problems"]:
        ctx.out.problem(prob)
    lg = _log()
    from . import budget as budget_mod
    try:
        lg.sync(ctx.crm, "state", now=ctx.now, max_calls=int(fs["max_calls"]))
    except budget_mod.BudgetExhausted:
        raise
    except Exception as exc:  # noqa: BLE001
        ctx.out.problem("could not read the account's status changes (%s); the daily conversions run still covers "
                        "them" % str(exc)[:160])
    mark = _iso(history.kv_get(NOW_MARK, "")) or (ctx.now - timedelta(hours=24))
    through = lg.synced_through("state") if hasattr(lg, "synced_through") else None
    upto = min(ctx.now, _iso(through) or ctx.now)
    leads = _inbound_leads(ctx.now, st)
    work: dict[str, tuple] = {}
    for e in lg.events("property.status.updated", since=mark - timedelta(hours=6), until=upto + timedelta(seconds=1)):
        uuid = str(e.get("resource") or "")
        if uuid in leads:
            work[uuid] = (str((e.get("data") or {}).get("to") or ""), e.get("when"))
    pending = [str(r["key"])[len(PENDING):] for r in history.kv_items(PENDING, limit=500)]
    auto = ctx.live and auto_release_on(ctx.policy)
    collected: dict[str, dict] = {}
    held: Counter = Counter()
    setup: list = []
    sent_lines: list = []
    reads = 0

    def take(res: dict) -> None:
        held.update(res.get("held") or {})
        setup.extend(res.get("setup") or [])
        for prob in res.get("problems") or []:
            ctx.out.problem(prob)
        for it in res.get("items") or []:
            collected.setdefault(it["key"], it)
        if res.get("status") in ("sent", "held") and res.get("line"):
            sent_lines.append(res["line"])

    for uuid, (status, when) in work.items():
        take(fire_for_record(uuid, now=ctx.now, live=True if auto else None, status=status, dry=not auto,
                             pol=ctx.policy, lead=leads[uuid], reached=when))
    for uuid in pending:
        if uuid in work:
            if ctx.live:
                history.kv_del(PENDING + uuid)
            continue
        row = history.kv_get(PENDING + uuid, "")
        if (_iso(row) or ctx.now) < ctx.now - timedelta(days=7):
            history.kv_del(PENDING + uuid)          # the daily run has covered it by now
            continue
        if reads >= int(fs["max_records"]):
            held["left for the next run: past the %d record reads a run" % int(fs["max_records"])] += 1
            continue
        reads += 1
        take(fire_for_record(uuid, now=ctx.now, live=True if auto else None, crm=ctx.crm, dry=not auto,
                             pol=ctx.policy, lead=leads.get(uuid)))
        if ctx.live:
            history.kv_del(PENDING + uuid)
    history.kv_set(NOW_MARK, _stamp(upto))
    for s in dict.fromkeys(setup):
        ctx.out.problem(s)
    for why, n in held.items():
        ctx.out.tally["not sent: %s" % why] += n
    ctx.out.found = len(work) + reads
    if auto:
        if sent_lines:
            ctx.out.acted += len(sent_lines)
            ctx.out.head = "Sent at once (auto release is on): %d inbound lead%s reached a new stage." % (
                len(sent_lines), "" if len(sent_lines) == 1 else "s")
            for ln in sent_lines[:int(fs["lines"])]:
                ctx.out.line(ln)
        return
    items = list(collected.values())
    if not items:
        return                               # a quiet quarter hour: nothing to say
    _send_or_stage(ctx, items, dict(st, lines=fs["lines"]), _profile(), conv_id,
                   "inbound leads whose status changed in the last quarter hour", False)


# ---------------------------------------------------------------------- releases
def _batch_or_raise(batch_id: int, kind: str) -> dict:
    b = ledger.batch(int(batch_id))
    if not b:
        raise SystemExit("no batch %d" % batch_id)
    if b["kind"] != kind:
        raise SystemExit("batch %d is a %s batch" % (batch_id, b["kind"]))
    if b["status"] != "staged":
        raise SystemExit("batch %d is %s, not staged" % (batch_id, b["status"]))
    return b


def _release_negatives(items: list, commit: bool, ads, why_count: Counter) -> tuple[int, list, list]:
    """(added, problems, kept) for the add_negative items of a batch."""
    if not items:
        return 0, [], []
    if not ads.ready():
        why_count["Google Ads is not connected (missing: %s)" % ", ".join(ads.missing())] += len(items)
        return 0, ["Google Ads has not been set up for the inbound team (missing: %s); the negatives wait"
                   % ", ".join(ads.missing())], []
    try:
        existing = gads.existing_negatives(ads)
        ours = gads.positive_keywords(ads)
    except gads.AdsError as exc:
        why_count["the campaigns could not be read"] += len(items)
        return 0, ["could not read the campaigns before adding the negatives (%s)" % str(exc)[:200]], []
    kept = []
    for it in items:
        camp, text, match = str(it.get("campaign_id") or ""), str(it.get("text") or ""), str(it.get("match_type") or "")
        if (text.lower(), match) in existing.get(camp, set()):
            why_count["already a negative on that campaign"] += 1
            continue
        if any(gads.blocks(text, match, kw) for kw in ours.get(camp, [])):
            why_count["would block a keyword the campaign bids on"] += 1
            continue
        kept.append(it)
    if not commit or not kept:
        return 0, [], kept
    try:
        res = gads.add_negatives(ads, kept)
    except gads.AdsError as exc:
        why_count["Google refused the negatives"] += len(kept)
        return 0, ["Google refused the negatives (%s)" % str(exc)[:200]], kept
    for r in res.get("rejected") or []:
        why_count["Google refused it: %s" % r.get("why", "")[:80]] += 1
    return int(res.get("accepted") or 0), list(res.get("lines") or [])[:3], kept


def _release_budgets(items: list, commit: bool, graph, why_count: Counter, now: datetime) -> tuple[int, list, list]:
    """(changed, problems, kept) for the meta_budget items: each ad set read fresh first. A budget changed in
    the last 24 hours (by our own release, or the ad set edited since) or reading other than what the watch saw
    is held: one change per ad set per day, and never over a person's own change."""
    if not items:
        return 0, [], []
    if not graph.ready():
        why_count["Meta is not connected (missing: META_ACCESS_TOKEN)"] += len(items)
        return 0, ["Meta has not been set up for the inbound team (missing: META_ACCESS_TOKEN); the budget steps wait"], []
    kept, problems, changed = [], [], 0
    for it in items:
        aid = str(it.get("adset_id") or "")
        try:
            cur = meta.get_adset(aid, graph=graph)
        except meta.MetaError as exc:
            why_count["the ad set could not be read (%s)" % str(exc)[:40]] += 1
            continue
        ours = _iso(history.kv_get(BUDGET_MARK + aid, ""))
        edited = _iso(cur.get("updated_time"))
        if ours and now - ours < timedelta(hours=BUDGET_GAP_HOURS):
            why_count["its budget was changed in the last 24 hours (one change a day)"] += 1
            continue
        if abs(float(cur.get("daily") or 0) - float(it.get("from") or 0)) >= 0.01:
            why_count["its budget reads %s now, not the %s the watch saw" % (_dollars(cur.get("daily")), _dollars(it.get("from")))] += 1
            continue
        if edited and now - edited < timedelta(hours=BUDGET_GAP_HOURS):
            why_count["the ad set was edited in the last 24 hours (one change a day)"] += 1
            continue
        kept.append(it)
        if not commit:
            continue
        to = float(it.get("to") or 0)
        try:
            after = meta.set_adset_budget(aid, to, graph=graph)
        except meta.MetaError as exc:
            why_count["Meta refused the change"] += 1
            problems.append("Meta refused the budget for %s (%s)" % (it.get("adset") or aid, str(exc)[:160]))
            continue
        good = (str(after.get("status") or "").upper() == "PAUSED") if to <= 0 else abs(float(after.get("daily") or 0) - to) < 0.01
        if not good:
            why_count["the change did not read back"] += 1
            problems.append("The budget for %s did not read back as %s after the change" % (
                it.get("adset") or aid, "paused" if to <= 0 else _dollars(to)))
            continue
        history.kv_set(BUDGET_MARK + aid, _stamp(now))
        changed += 1
    return changed, problems, kept


def release_ads_change(batch_id: int, *, commit: bool = False, ads=None, graph=None, now: datetime | None = None, **kw) -> dict:
    """A person releases staged ad changes: campaign negatives (each checked again: not on the campaign
    already, not blocking a keyword the campaign bids on) and Meta budget steps (each ad set read fresh: held
    when its budget changed in the last 24 hours or no longer reads what the watch saw; else the new daily
    budget is set, 0 pauses it, and read back). Dry unless commit."""
    b = _batch_or_raise(batch_id, KIND_CHANGE)
    items = list(b["items"])
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    why_count: Counter = Counter()
    negs = [it for it in items if it.get("action") == "add_negative"]
    steps = [it for it in items if it.get("action") == "meta_budget"]
    for it in items:
        if it.get("action") not in ("add_negative", "meta_budget"):
            why_count["no release for %s yet" % it.get("action")] += 1
    ads = (ads or gads.client(_profile())) if negs else ads
    graph = (graph or meta.client()) if steps else graph
    added, n_prob, n_kept = _release_negatives(negs, commit, ads, why_count) if negs else (0, [], [])
    moved, b_prob, b_kept = _release_budgets(steps, commit, graph, why_count, now) if steps else (0, [], [])
    if not commit:
        return {"batch": int(batch_id), "dry": True, "sent": len(n_kept) + len(b_kept), "of": len(items),
                "would_hold": dict(why_count), "problems": (n_prob + b_prob)[:3]}
    done = added + moved
    if negs and not added and n_prob and not steps:
        return {"batch": int(batch_id), "sent": 0, "of": len(items), "problems": n_prob[:3],
                "next": "Nothing changed; the batch is still staged."}
    ledger.batch_set(int(batch_id), "sent" if done else "held",
                     {"added": added, "budgets": moved, "held": dict(why_count), "lines": (n_prob + b_prob)[:5]})
    results = {}
    if negs:
        results["negative(s) added"] = added
    if steps:
        results["budget change(s)"] = moved
    results["held back"] = sum(why_count.values())
    nxt = []
    if added:
        nxt.append("the negatives are on their campaigns; next week's search term check leaves them out")
    if moved:
        nxt.append("the new budgets are set; tomorrow's watch judges them again")
    return {"batch": int(batch_id), "sent": done, "of": len(items), "usd": 0.0, "results": results,
            "problems": (n_prob + b_prob)[:3],
            "next": ("%s%s" % (nxt[0][:1].upper(), "; ".join(nxt)[1:])) if nxt else "Nothing was changed"}


def release_ad_conversions(batch_id: int, *, commit: bool = False, ads=None, graph=None, crm=None, dm=None,
                           now: datetime | None = None, **kw) -> dict:
    """A person releases staged conversions. Each is checked again first: the person has not declined ad data
    use, it was not sent before, and a stage's record is still at that stage or past it. Then everything goes
    through _upload_items: Google on the configured path (Data Manager by default), Meta as events. Dry unless
    commit."""
    b = _batch_or_raise(batch_id, KIND_CONV)
    items = list(b["items"])
    from . import policy as policy_mod
    try:
        st = conv_settings((POLICY or policy_mod.load()).stage(b["stage"]))
    except Exception:  # noqa: BLE001  (a stage that is gone: the defaults still name the stages)
        st = dict(CONV)
    crm = _crm_client(crm)
    p = _profile()
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    kept, why_count = [], Counter()
    for it in items:
        if it.get("stage") == LEAD_STAGE:
            if _lead_sent(it["lead_id"]):
                why_count["sent before"] += 1
                continue
            if tracking.ad_consent(_lead_body(it["lead_id"])) == "denied":
                why_count["the person declined ad data use"] += 1
                continue
            kept.append(it)
            continue
        if _sent_rank(it["platform"], it["lead_id"]) >= int(it["rank"]):
            why_count["sent before"] += 1
            continue
        if tracking.ad_consent(_lead_body(it["lead_id"])) == "denied":
            why_count["the person declined ad data use"] += 1
            continue
        try:
            rec = crm.record(it["record_uuid"])
        except Exception as exc:  # noqa: BLE001
            why_count["the record could not be read (%s)" % str(exc)[:40]] += 1
            continue
        _, rank = stage_of(_status(rec), st)
        if rank < int(it["rank"]):
            why_count["the record is no longer at %s" % it["stage"]] += 1
            continue
        kept.append(it)
    if not commit:
        return {"batch": int(batch_id), "dry": True, "sent": len(kept), "of": len(items), "would_hold": dict(why_count)}
    res = _upload_items(kept, st=st, p=p, ads=ads, graph=graph, dm=dm, now=now)
    why_count.update(res["held"])
    sent_ok = res["sent"]
    ledger.batch_set(int(batch_id), "sent" if sent_ok else "held",
                     {"google": res["google"], "meta": res["meta"], "held": dict(why_count), "problems": res["problems"][:5]})
    return {"batch": int(batch_id), "sent": len(sent_ok), "of": len(items), "usd": 0.0,
            "results": {"Google conversion(s)": res["google"], "Meta event(s)": res["meta"],
                        "held back": sum(why_count.values())},
            "problems": res["problems"][:3],
            "next": ("The ads now know which inbound leads became real sellers" if sent_ok else "Nothing was sent")}
