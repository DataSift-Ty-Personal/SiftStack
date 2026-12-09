"""Nova's two stages: the weekly inbound scoreboard and the inbound speed-to-lead clock.

  inboundreport  weekly. Every inbound lead the history kept in the window, by channel (a Business
                 Profile call apart from a web visit, organic search, an AI referral, Bing or Apple Maps, a
                 directory, YouTube, a referral, beside the paid channels), the ad spend Penn's daily ads
                 watch keeps (history snapshots "google_ads" and "meta"), cost per lead, appointment,
                 contract and deal (roi.rollup) with advice only where the sample carries it
                 (roi.recommend), speed to lead, and what the history holds for the map rank grids, the
                 reviews and site health, with what changed on the window before. Beside them, what's
                 normal for a market this size (inbound/benchmarks.py: each paid channel's cost per lead,
                 qualified rate, lead to appointment and cost per contract, a verdict only past 20 leads),
                 leads and qualified leads by seller avatar (the intake's body["avatar"]) with the spend an
                 ad set or ad group name ties to each, the junk share from the intake's quality check, and
                 the newest lead month old enough (120 days) to read as a cohort. A report kind: it posts
                 every run, so its schedule is weekly. Read only.
  inboundclock   every 15 minutes in calling hours. An inbound lead nobody has called within
                 alert_minutes (10) raises ONE alert naming the first name, the street and the channel,
                 never the phone. "Called" is decided the way the speed-to-lead stage decides it
                 (leadclock.first_call over the shared call log copy), and by the lead's own number when the
                 lead is not in DataSift yet. A lead the intake set to New Lead is left to the account's
                 speed_to_lead stage when that stage acts on this box (it pings at 5 and 15 minutes), so
                 nobody is told the same thing three times. Read only.

The clock counts in its own calling window (hours, default 08:00-20:00; days, default Mon to Sat): a seller
who asked for a call on a Saturday morning gets one, while the playbook's business hours stay what they are
for everything the team starts. An alert names the day when the lead came in on an earlier day, so a lead
still waiting the next morning is said once more, and never more than once a day.

build_report() is shared with Nova's inbound_report, channel_roi and budget_plan workflows.
"""
from __future__ import annotations

import csv
import difflib
import logging
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .. import config
from . import activity, budget, ledger

log = logging.getLogger(__name__)

SKIP = ("duplicate", "test", "empty")
UNREAD = ("unfetched",)     # a Meta lead whose answers could not be read: counted in the report, never clocked
DEFAULT_SPEND = {"google_ads": "google_ads", "meta": "meta"}     # history snapshot source -> channel detail key
DEFAULT_SITE = ("site_health",)        # Scout's weekly crawl (inbound_seo.site_snapshot), read for site health
SITE_KEYS = ("problems", "issues", "pages", "crawled", "broken", "score", "performance", "seo", "accessibility")
CLOCK_KNOWN = {"alert_minutes", "window_hours", "hours", "days", "defer_to", "sync", "max_reads", "max_lines",
               "lead_manager_id", "lead_manager", "floor_days", "max_log_calls"}
REPORT_KNOWN = {"days", "max_reads", "spend_sources", "site_sources", "fee_field", "sync", "top",
                "target_cost_per_contract", "clock_stage", "floor_days", "max_log_calls", "cohort", "cohort_reads"}
GENERIC = {"daily_usd", "max_records", "lane", "gate_allow", "fast_lane", "slack", "covers", "read_fields"}
DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


# ---------------------------------------------------------------------- small helpers
def _z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _when(text) -> datetime | None:
    if isinstance(text, datetime):
        return text if text.tzinfo else text.replace(tzinfo=timezone.utc)
    try:
        return datetime.fromisoformat(str(text or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def _money(v) -> str:
    return "$" + "{:,.0f}".format(float(v or 0))


def _mins(m: float) -> str:
    m = max(0.0, float(m))
    if m < 90:
        return "%d minute%s" % (round(m), "" if round(m) == 1 else "s")
    h = m / 60.0
    if h < 36:
        return "%.1f hours" % h
    return "%.1f days" % (h / 24.0)


def _n(count: int, word: str) -> str:
    return "%d %s%s" % (count, word, "" if count == 1 else "s")


def _first(lead: dict) -> str:
    from inbound import intake
    return intake._say(lead.get("first_name"), 30) or "A seller"


def _street(lead: dict) -> str:
    from inbound import intake
    return intake._say(lead.get("street"), 60) or "no address given"


def _label(key: str) -> str:
    from inbound import intake
    return intake.detail_label(key)


# ---------------------------------------------------------------------- the clock's window
class Window:
    """The clock's own calling hours in the playbook's time zone, shaped like a Policy so
    leadclock.business_open reads it."""

    def __init__(self, tz: str = "America/New_York", hours: tuple = (480, 1200), days=frozenset(range(6))):
        self.tz, self.hours, self.days = tz, tuple(hours), frozenset(days)

    def in_business_hours(self, now: datetime) -> bool:
        local = now.astimezone(ZoneInfo(self.tz))
        m = local.hour * 60 + local.minute
        return local.weekday() in self.days and self.hours[0] <= m < self.hours[1]


def _hours(text) -> tuple | None:
    try:
        a, b = str(text).split("-")
        ha, ma = (int(x) for x in a.split(":"))
        hb, mb = (int(x) for x in b.split(":"))
        start, end = ha * 60 + ma, hb * 60 + mb
        return (start, end) if 0 <= start < end <= 24 * 60 else None
    except ValueError:
        return None


def _days(v) -> frozenset | None:
    items = v if isinstance(v, (list, tuple)) else [v]
    out = set()
    for d in items:
        k = str(d).strip().lower()[:3]
        if k not in DAY_NAMES:
            return None
        out.add(DAY_NAMES.index(k))
    return frozenset(out) if out else None


def window_of(st, pol) -> Window:
    tz = getattr(pol, "tz", "") or "America/New_York"
    hours = _hours(st.get("hours", "08:00-20:00") if st is not None else "08:00-20:00") or (480, 1200)
    days = _days(st.get("days", DAY_NAMES[:6]) if st is not None else DAY_NAMES[:6]) or frozenset(range(6))
    return Window(tz, hours, days)


def business_open(when: datetime, win: Window) -> datetime:
    from .leadclock import business_open as _open
    return _open(when, win)


# ---------------------------------------------------------------------- leads and calls
def window_leads(since: datetime, until: datetime | None = None) -> list[dict]:
    """The leads the history kept in a window, repeats, tests and empty deliveries left out."""
    from inbound import intake
    rows = intake.leads(_z(since), _z(until) if until else "")
    return [r for r in rows if str(r.get("status") or "") not in SKIP]


def owner_of(crm, record_uuid: str, reads: dict) -> str:
    """The owner behind a lead's record (calls are logged under the owner): the intake's own fact, then
    any stage's, then one capped read."""
    if not record_uuid:
        return ""
    f = ledger.fact(record_uuid, "inbound_lead")
    if isinstance(f, dict) and f.get("owner"):
        return str(f["owner"])
    known = ledger.fact(record_uuid, "owner_uuid")
    if known:
        return str(known)
    if crm is None or reads["n"] >= reads["max"]:
        reads["skipped"] = reads.get("skipped", 0) + 1
        return ""
    reads["n"] += 1
    try:
        rec = crm.record(record_uuid) or {}
    except budget.BudgetExhausted:
        raise
    except Exception:  # noqa: BLE001  (one unreadable record must not stop the clock)
        reads["failed"] = reads.get("failed", 0) + 1
        return ""
    owner = str((rec.get("owner") or {}).get("uuid") or "")
    if owner:
        ledger.set_fact(record_uuid, "owner_uuid", owner)
    return owner


def first_call_number(number: str, start: datetime, until: datetime | None = None) -> tuple[datetime | None, bool]:
    """leadclock.first_call, for a number instead of an owner: (when the number was first called after
    `start`, whether a call was already going when the lead came in). A missed inbound call is no call."""
    if not number:
        return None, False
    calls = [d for d in activity.events(activity.CALLS, since=start - timedelta(minutes=20), until=until)
             if (d.get("data") or {}).get("number") == number and d["event_type"] != "owner.call.missed"]
    if any(d["when"] <= start for d in calls):
        return None, True
    for d in calls:
        if d["data"].get("direction") != "inbound" or d["event_type"] == "owner.call.received":
            return d["when"], False
    return None, False


def called(row: dict, crm, reads: dict) -> tuple[datetime | None, bool, bool]:
    """(first call, on a call already, the lead's calls can be seen in the log). The owner's own calls
    when the record is known; the lead's number either way."""
    from .leadclock import first_call
    start = _when(row.get("received_at"))
    if start is None:
        return None, False, False
    owner = owner_of(crm, str(row.get("record_uuid") or ""), reads)
    when, on = (first_call(owner, start) if owner else (None, False))
    if not (when or on):
        w2, on2 = first_call_number(str((row.get("lead") or {}).get("phone") or ""), start)
        when, on = w2, on2
    return when, on, bool(owner)


def speed(rows: list[dict], crm, reads: dict, now: datetime, win: Window) -> dict:
    """Minutes from the moment someone could call (the window's opening) to the first call, over the leads."""
    waits, never, on = [], 0, 0
    for r in rows:
        start = _when(r.get("received_at"))
        if start is None or start > now:
            continue
        when, oncall, _known = called(r, crm, reads)
        if oncall:
            on += 1
        elif when:
            waits.append(max(0.0, (when - business_open(start, win)).total_seconds() / 60.0))
        else:
            never += 1
    waits.sort()
    return {"called": len(waits), "never": never, "on_call": on,
            "median": waits[len(waits) // 2] if waits else None, "slowest": waits[-1] if waits else None}


def speed_line(sp: dict) -> str:
    if not (sp["called"] or sp["never"] or sp["on_call"]):
        return ""
    from inbound import benchmarks
    parts = []
    if sp["called"]:
        parts.append("median %s to the first call (normal %s), slowest %s over %s" % (
            _mins(sp["median"]), benchmarks.range_text("speed_to_dial_minutes"), _mins(sp["slowest"]),
            _n(sp["called"], "lead")))
    if sp["on_call"]:
        parts.append("%d answered on the call they came in on" % sp["on_call"])
    if sp["never"]:
        parts.append("%d never called" % sp["never"])
    return "Speed to lead: %s." % "; ".join(parts)


# ---------------------------------------------------------------------- the clock
def _defer(st, pol, now: datetime | None = None) -> str:
    """The account's own speed-to-lead stage, when it acts on this box and is inside its own hours right
    now: it pings on every New Lead. Outside them (an evening, a Saturday) this clock alerts by itself, or
    a lead that came in after the other stage stopped would wait until it starts again."""
    sid = str(st.get("defer_to", "speed_to_lead") or "").strip()
    other = (getattr(pol, "stages", None) or {}).get(sid) if sid else None
    if other is None or other.mode != "live" or not config.stage_live(other.spend, other.id):
        return ""
    if now is not None and not runs_now(other, now, getattr(pol, "tz", "") or ""):
        return ""
    return sid


def runs_now(stage, now: datetime, tz: str = "") -> bool:
    """Whether a stage that runs every few minutes is inside its own schedule's days and window now."""
    from .. import scheduler
    for text in getattr(stage, "schedule", None) or []:
        try:
            spec = scheduler.parse(text, tz)
        except Exception:  # noqa: BLE001  (an unreadable schedule never counts as running)
            continue
        if not spec.every_min:
            continue
        local = now.astimezone(ZoneInfo(spec.tz))
        if local.weekday() not in spec.days:
            continue
        minute = local.hour * 60 + local.minute
        if spec.window is None or spec.window[0] <= minute <= spec.window[1]:
            return True
    return False


def alert_text(row: dict, now: datetime, tz: str, known: bool) -> str:
    """One stable sentence per lead and day: the first name, the street and the channel, never the phone."""
    lead = row.get("lead") or {}
    zone = ZoneInfo(tz)
    start = _when(row.get("received_at")).astimezone(zone)
    day = "" if start.date() == now.astimezone(zone).date() else " %s" % start.strftime("%A")
    at = start.strftime("%I:%M%p").lstrip("0").lower()
    text = "Call now: %s at %s, an inbound lead from %s that came in%s at %s, has" % (
        _first(lead), _street(lead), _label(row.get("channel") or "unknown"), day, at)
    if known:
        return text + " not been called."
    return text + " no call in the log yet (it is not in DataSift, so a call made outside it would not show)."


def run_inboundclock(ctx) -> None:
    st = ctx.stage
    if st.get("sync", True):
        from .leadclock import sync_logs
        was = getattr(ctx.crm, "priority", None)
        if was is not None:
            ctx.crm.priority = True       # measured in minutes: it may use the share held back for urgent work
        try:
            ok = sync_logs(ctx, ("calls",))
        finally:
            if was is not None:
                ctx.crm.priority = was
        if not ok:
            ctx.out.head = "The call log is behind, so the inbound clock was not read this run."
            return
    win = window_of(st, ctx.policy)
    alert_m = float(st.get("alert_minutes", 10))
    hours = float(st.get("window_hours", 72))
    rows = window_leads(ctx.now - timedelta(hours=hours), ctx.now)
    ctx.out.found = len(rows)
    if not rows:
        return                                 # no inbound lead: nothing to say, nothing posts
    defer = _defer(st, ctx.policy, ctx.now)
    reads = {"n": 0, "max": int(st.get("max_reads", 20)), "skipped": 0, "failed": 0}
    open_now = win.in_business_hours(ctx.now)
    zone = ZoneInfo(win.tz)
    waits, waiting = [], []
    for r in rows:
        if str(r.get("status") or "") in UNREAD:
            ctx.out.tally["Meta leads whose answers could not be read (open them in Meta's leads center)"] += 1
            continue
        start = _when(r.get("received_at"))
        if start is None or start > ctx.now:
            continue
        when, oncall, known = called(r, ctx.crm, reads)
        if oncall:
            ctx.out.tally["inbound leads answered on the call they came in on"] += 1
            continue
        opened = business_open(start, win)
        if when:
            waits.append(max(0.0, (when - opened).total_seconds() / 60.0))
            continue
        waited = max(0.0, (ctx.now - opened).total_seconds() / 60.0)
        waiting.append((r, waited, known))
        if not open_now or waited < alert_m:
            continue
        if defer and str(r.get("status") or "") == "new lead":
            ctx.out.tally["new leads left to %s (it pings at 5 and 15 minutes)" % defer] += 1
            continue
        ctx.out.alert(alert_text(r, ctx.now, win.tz, known))
        ctx.out.tally["inbound leads alerted"] += 1
    if reads.get("skipped"):
        ctx.out.tally["inbound leads not checked against the call log this run (read cap)"] += reads["skipped"]
    for r, waited, _known in waiting[:int(st.get("max_lines", 10))]:
        lead = r.get("lead") or {}
        start = _when(r.get("received_at")).astimezone(zone)
        ctx.out.line("%s at %s: %s, in at %s, waiting %s" % (
            _first(lead), _street(lead), _label(r.get("channel") or "unknown"),
            start.strftime("%a %I:%M%p").replace(" 0", " ").lower(), _mins(waited)))
    if len(waiting) > int(st.get("max_lines", 10)):
        ctx.out.line("and %d more" % (len(waiting) - int(st.get("max_lines", 10))))
    if waits:
        waits.sort()
        ctx.out.line("Called: %s, median %s to the first call, slowest %s." % (
            _n(len(waits), "inbound lead"), _mins(waits[len(waits) // 2]), _mins(waits[-1])))
    if waiting:
        ctx.out.head = "%s waiting on a first call." % _n(len(waiting), "inbound lead")
    elif waits:
        ctx.out.head = "Every inbound lead in the last %d hours has been called." % int(hours)
    else:
        ctx.out.head = "No inbound lead is waiting on a call."


# ---------------------------------------------------------------------- the report
def _deals() -> dict:
    try:
        from . import dealsource
        return {d["record_uuid"]: d for d in dealsource.deals()}
    except Exception:  # noqa: BLE001  (no closing table yet: nothing counts as closed)
        return {}


QUALIFIED_STATUSES = ("hot lead", "warm lead", "cold lead")     # the default on inbound_ad_conversions too


def qualified_statuses(pol=None) -> frozenset:
    """The statuses that mean a qualified lead: the conversion stage's own qualified_statuses when the playbook
    sets them, else Hot, Warm and Cold Lead."""
    st = (getattr(pol, "stages", None) or {}).get("inbound_ad_conversions") if pol is not None else None
    got = st.get("qualified_statuses") if st is not None else None
    if isinstance(got, (list, tuple)) and got and all(isinstance(x, str) for x in got):
        return frozenset(x.strip().lower() for x in got if x.strip())
    return frozenset(QUALIFIED_STATUSES)


def stage_word(status: str, qualified=None) -> str:
    """A record's status as a funnel stage for roi.rollup. A closed deal is read from the closings the
    brain recorded (dealsource), never from a Sold status, which also marks a house someone else bought.
    A qualified status (Hot, Warm or Cold Lead by default) reads as "qualified"."""
    s = str(status or "").strip().lower()
    if s in ("under_contract", "transactions", "push_deal") or "contract" in s:
        return "contract"
    if s == "underwrite" or "offer" in s:
        return "offer"
    if any(w in s for w in ("appoint", "walk", "booked")):
        return "appointment"
    if s and s in (qualified if qualified is not None else QUALIFIED_STATUSES):
        return "qualified"
    return "lead"


def lead_stage(crm, row: dict, reads: dict, deals: dict, qualified=None, max_age_hours: float = 12) -> str:
    u = str(row.get("record_uuid") or "")
    if not u:
        return "lead"
    if u in deals:
        return "closed"
    f = ledger.fact(u, "inbound_status", max_age=timedelta(hours=max_age_hours))
    status = f.get("status") if isinstance(f, dict) else None
    if status is None:
        if crm is None or reads["n"] >= reads["max"]:
            reads["skipped"] = reads.get("skipped", 0) + 1
            return "lead"
        reads["n"] += 1
        try:
            rec = crm.record(u) or {}
        except budget.BudgetExhausted:
            raise
        except Exception:  # noqa: BLE001
            reads["failed"] = reads.get("failed", 0) + 1
            return "lead"
        s = rec.get("status")
        status = str((s.get("value") or s.get("title")) if isinstance(s, dict) else (s or "")).strip().lower()
        ledger.set_fact(u, "inbound_status", {"status": status})     # the report's own memory for 12 hours
    return stage_word(status, qualified)


def _fee(crm, record_uuid: str, label: str) -> float:
    if not (crm and label):
        return 0.0
    try:
        have = {str(k).strip().lower(): v for k, v in (crm.custom_fields(record_uuid) or {}).items()}
    except Exception:  # noqa: BLE001
        return 0.0
    kept = "".join(ch for ch in str(have.get(label.strip().lower()) or "") if ch.isdigit() or ch == ".")
    try:
        return float(kept) if kept else 0.0
    except ValueError:
        return 0.0


def _usd(r: dict):
    for k in ("spend", "spend_usd", "cost", "cost_usd", "amount", "usd"):
        v = r.get(k)
        try:
            if v not in (None, ""):
                return float(v)
        except (TypeError, ValueError):
            continue
    if r.get("cost_micros") not in (None, ""):
        try:
            return float(r["cost_micros"]) / 1e6
        except (TypeError, ValueError):
            return None
    t = r.get("totals")
    return _usd(t) if isinstance(t, dict) else None


def spend(since_day: str, until_day: str = "", sources: dict | None = None) -> tuple[dict, dict, dict]:
    """(dollars by channel, the leads each platform claims by channel, snapshot days found per source),
    from the snapshots Penn's ads watch keeps. A platform's own lead count is shown beside the CRM's,
    never used to judge a channel."""
    from inbound import history
    usd, claimed, days = defaultdict(float), defaultdict(float), {}
    for src, key in (sources or DEFAULT_SPEND).items():
        n = 0
        for r in history.snapshots(str(src), since=since_day):
            if until_day and str(r.get("day") or "") >= until_day:
                continue
            v = _usd(r)
            if v is None:
                continue
            usd[str(key)] += v
            n += 1
            for k in ("leads", "conversions"):
                try:
                    if r.get(k) not in (None, ""):
                        claimed[str(key)] += float(r[k])
                        break
                except (TypeError, ValueError):
                    continue
        days[str(src)] = n
    return dict(usd), dict(claimed), days


def _grid_keywords() -> list[str]:
    from inbound import history
    fn = getattr(history, "grid_keywords", None)
    if callable(fn):
        return [str(k) for k in fn()]
    rows = history._run("SELECT keyword, MAX(id) AS i FROM grids GROUP BY keyword ORDER BY i DESC")
    return [str(r["keyword"]) for r in rows if r.get("keyword")]


def grid_lines(since: datetime, top: int = 3) -> list[str]:
    """The latest rank grid for each keyword against the last one before the window."""
    from inbound import history
    out = []
    for kw in _grid_keywords()[:top]:
        trend = history.grid_trend(kw, n=12)
        if not trend:
            continue
        last = trend[-1]
        before = [t for t in trend[:-1] if (_when(t.get("at")) or since) < since]
        prev = before[-1] if before else (trend[-2] if len(trend) > 1 else None)
        when = _when(last.get("at"))
        bits = []
        if last.get("solv") is not None:
            bits.append("share of the map pack %s%%%s" % (
                "{:.0f}".format(last["solv"]),
                (" (was %s%%)" % "{:.0f}".format(prev["solv"])) if prev and prev.get("solv") is not None else ""))
        if last.get("atrp") is not None:
            bits.append("average rank %s%s" % (
                "{:.1f}".format(last["atrp"]),
                (" (was %s)" % "{:.1f}".format(prev["atrp"])) if prev and prev.get("atrp") is not None else ""))
        if bits:
            out.append("Map rank for %s: %s%s." % (kw, ", ".join(bits),
                                                   (", scanned %s" % when.strftime("%b %d").replace(" 0", " ")) if when else ""))
    return out


def _reviews() -> list[dict]:
    from inbound import history
    fn = getattr(history, "reviews_since", None)
    if callable(fn):
        return list(fn(""))
    return history._run("SELECT rating, at, replied FROM reviews")


def review_lines(since: datetime) -> list[str]:
    rows = _reviews()
    if not rows:
        return []
    cut = _z(since)
    new = [r for r in rows if str(r.get("at") or "") >= cut]
    rated = [int(r.get("rating") or 0) for r in rows if int(r.get("rating") or 0)]
    waiting = sum(1 for r in rows if not r.get("replied"))
    avg = (sum(rated) / len(rated)) if rated else None
    text = "Reviews: %s in the window, %d seen in all%s; %s without a reply." % (
        _n(len(new), "new review"), len(rows), (", average %.1f stars" % avg) if avg else "", _n(waiting, "review"))
    return [text]


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _problem_count(s: dict) -> int | None:
    issues, site = (s or {}).get("issues"), (s or {}).get("site")
    if not isinstance(issues, dict) and not isinstance(site, list):
        return None
    return sum(int(v) for v in (issues or {}).values() if _num(v) is not None) + len(site or [])


def health_line(last: dict, prev: dict) -> str:
    """Scout's weekly crawl (the site_health snapshot) against the one before it: pages crawled, problems,
    broken links, the PageSpeed performance score, the real visitors' verdicts, and what is new or fixed."""
    prev = prev or {}

    def was(cur, before) -> str:
        return (" (was %s)" % "{:g}".format(before)) if before is not None and before != cur else ""

    bits = []
    if _num(last.get("crawled")) is not None:
        bits.append(_n(int(last["crawled"]), "page") + " crawled")
    n = _problem_count(last)
    if n is not None:
        bits.append(_n(n, "problem") + was(n, _problem_count(prev) if prev else None))
    if _num(last.get("broken")) is not None:
        bits.append(_n(int(last["broken"]), "broken link") + was(last["broken"], _num(prev.get("broken"))))
    if _num(last.get("perf")) is not None:
        bits.append("mobile performance %s of 100%s" % ("{:g}".format(last["perf"]), was(last["perf"], _num(prev.get("perf")))))
    field = last.get("field") if isinstance(last.get("field"), dict) else {}
    weak = sorted(k for k, v in field.items() if v and str(v).lower() != "good")
    if weak:
        bits.append("real visitors are not in the good range on %s" % ", ".join(weak[:3]))
    if prev:
        a = set(prev.get("issues") or {}) | set(prev.get("site") or [])
        b = set(last.get("issues") or {}) | set(last.get("site") or [])
        say_new, say_old = last.get("examples") or {}, prev.get("examples") or {}
        new = [str(say_new.get(k, k)) for k in sorted(b - a)]
        fixed = [str(say_old.get(k, k)) for k in sorted(a - b)]
        if new:
            bits.append("new: %s%s" % ("; ".join(x[:80] for x in new[:2]), (" and %d more" % (len(new) - 2)) if len(new) > 2 else ""))
        if fixed:
            bits.append(_n(len(fixed), "problem") + " fixed")
    if not bits:
        return ""
    return "Site health (crawl of %s): %s." % (last.get("day") or "an unknown day", ", ".join(bits))


def site_lines(sources) -> list[str]:
    from inbound import history
    out = []
    for src in sources or DEFAULT_SITE:
        snaps = history.snapshots(str(src))
        if not snaps:
            continue
        last, prev = snaps[-1], (snaps[-2] if len(snaps) > 1 else {})
        if str(src) == "site_health" or isinstance(last.get("issues"), dict):
            line = health_line(last, prev)
            if line:
                out.append(line)
            continue
        bits = []
        for k in SITE_KEYS:
            v = last.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                p = prev.get(k)
                bits.append("%s %s%s" % (k, "{:g}".format(v), (" (was %s)" % "{:g}".format(p)) if isinstance(p, (int, float))
                                         and not isinstance(p, bool) and p != v else ""))
            if len(bits) >= 3:
                break
        if bits:
            out.append("Site health (%s, %s): %s." % (src.replace("_", " "), last.get("day") or "", ", ".join(bits)))
    return out


def _profile():
    try:
        from inbound import profile
        return profile.load()
    except Exception:  # noqa: BLE001
        return {}


# ---------------------------------------------------------------------- what's normal, avatars, quality, cohorts
BENCH_PREFIX = {"google_ads": "google", "meta": "meta"}      # channel detail key -> the benchmarks' channel word
SPEND_LISTS = ("adsets", "ad_sets", "ad_groups", "adgroups", "campaigns")     # finest first: never two of one day
LEGACY_GROUPS = {"situation_inherited": "inherited", "situation_tenants": "landlord", "situation_condition": "repairs",
                 "situation_relocation": "moving", "situation_vacant": "vacant", "situation_divorce": "coowned",
                 "situation_coowned": "coowned", "situation_foreclosure": "deadline"}
FLAG_WORDS = {"duplicate": "duplicate", "out_of_area": "out of the area", "bad_phone": "bad number",
              "not_owner": "not the owner", "listed_with_agent": "listed with an agent", "test_or_bot": "test or bot"}


def avatar_of_name(name: str) -> str:
    """The avatar an ad set, ad group or campaign name carries ("AS01 Inherited house | as_is",
    "situation_inherited", one holding the id itself), or "" when it carries none."""
    n = str(name or "").strip().lower()
    if not n:
        return ""
    mod = _avatars_module()
    if mod is not None:
        try:
            got = str(mod.avatar_for_group(n) or "")
            if got and got != "general":
                return got
        except Exception:  # noqa: BLE001
            pass
    for group, aid in LEGACY_GROUPS.items():
        if group in n:
            return aid
    names = avatar_names()
    for aid in AVATAR_ORDER:
        nm = str(names.get(aid) or "").strip().lower()
        if re.search(r"(?<![a-z])%s(?![a-z])" % re.escape(aid), n) or (nm and nm in n):
            return aid
    return ""


def _day_items(r: dict) -> list:
    for field in SPEND_LISTS:
        items = r.get(field)
        if isinstance(items, list) and items:
            return items
    return []


def avatar_spend(since_day: str, until_day: str = "", sources: dict | None = None) -> dict:
    """Dollars by avatar from the ads watch's snapshots, where an ad set, ad group or campaign name (or its
    utm_content) carries an avatar. Spend whose names carry none is not tied to any avatar."""
    from inbound import history
    out: dict = defaultdict(float)
    for src in (sources or DEFAULT_SPEND):
        for r in history.snapshots(str(src), since=since_day):
            if until_day and str(r.get("day") or "") >= until_day:
                continue
            for it in _day_items(r):
                if not isinstance(it, dict):
                    continue
                aid = avatar_of_name(str(it.get("utm_content") or "")) or avatar_of_name(
                    str(it.get("name") or it.get("adset_name") or it.get("ad_group") or it.get("campaign") or ""))
                v = _usd(it)
                if aid and v:
                    out[aid] += v
    return dict(out)


def spend_by_month(since_day: str, until_day: str = "", sources: dict | None = None) -> dict:
    """{month: {channel: dollars}} from the ads watch's daily snapshots, for the cohort read."""
    from inbound import history
    out: dict = {}
    for src, key in (sources or DEFAULT_SPEND).items():
        for r in history.snapshots(str(src), since=since_day):
            day = str(r.get("day") or "")
            if until_day and day >= until_day:
                continue
            v = _usd(r)
            if v is None or len(day) < 7:
                continue
            m = out.setdefault(day[:7], {})
            m[str(key)] = m.get(str(key), 0.0) + v
    return out


def _body(row: dict) -> dict:
    for k in ("lead", "body"):
        v = row.get(k)
        if isinstance(v, dict) and v:
            return v
    return {}


def avatar_rows(cur: list, tied: dict, stages_read: bool) -> list[dict]:
    """Leads and qualified leads by avatar (the intake's body["avatar"]), with the spend tied to each."""
    from inbound import roi
    counts: dict = {}
    for r in cur:
        aid = _body(r).get("avatar")
        if not isinstance(aid, str) or not aid:
            continue
        c = counts.setdefault(aid, {"avatar": aid, "name": avatar_name(aid), "leads": 0, "qualified": 0})
        c["leads"] += 1
        if roi.is_qualified(str(r.get("stage") or "")):
            c["qualified"] += 1
    rows = []
    for aid, c in counts.items():
        spent = float(tied.get(aid) or 0)
        c["spend"] = round(spent, 2) if spent else None
        c["cost_per_qualified"] = round(spent / c["qualified"], 2) if spent and c["qualified"] and stages_read else None
        rows.append(c)
    rows.sort(key=lambda c: (-c["leads"], c["avatar"] == "general", c["name"]))
    return rows


def avatar_line(rows: list[dict], stages_read: bool) -> str:
    """Leads by avatar, the qualified ones when the stages were read, and the cost per qualified lead where
    an ad set's spend is tied to the avatar. When no spend is tied to any avatar it is said once, at the end.
    Nothing when no lead carries an avatar beyond the general one (a week of core ads has nothing to split)."""
    if not rows or all(c["avatar"] == "general" for c in rows):
        return ""
    any_tied = any(c.get("spend") for c in rows)
    bits = []
    for c in rows[:6]:
        inner = []
        if stages_read:
            inner.append(("%d qualified" % c["qualified"]) if c["qualified"] else "none qualified")
        if c.get("cost_per_qualified"):
            inner.append("%s a qualified lead" % _money(c["cost_per_qualified"]))
        elif c.get("spend"):
            inner.append("%s spent" % _money(c["spend"]))
        elif any_tied:
            inner.append("spend not tied")
        bits.append(("%s %d (%s)" % (c["name"], c["leads"], ", ".join(inner))) if inner else ("%s %d" % (c["name"], c["leads"])))
    more = (" and %d more" % (len(rows) - 6)) if len(rows) > 6 else ""
    tail = "" if any_tied else "; spend not tied to an avatar yet (no ad set or ad group name carries one)"
    return "By avatar: %s%s%s." % ("; ".join(bits), more, tail)


def quality(cur: list) -> dict:
    """The junk share from the intake's quality check (body["quality"]) and its top flags."""
    checked = junk = 0
    flags: Counter = Counter()
    for r in cur:
        q = _body(r).get("quality")
        if not isinstance(q, dict):
            continue
        checked += 1
        if q.get("junk"):
            junk += 1
            flags.update(str(f) for f in (q.get("flags") or []) if f)
    return {"checked": checked, "junk": junk, "unchecked": len(cur) - checked, "flags": flags.most_common(3),
            "share": round(100.0 * junk / checked, 1) if checked else None}


def quality_clause(q: dict) -> str:
    """The junk share in a few words, for the end of the By channel line: "junk 2 of 8 checked (25%, normal 15%
    or less): out of the area 1, duplicate 1"; "" when no lead was checked."""
    from inbound import benchmarks
    if not q.get("checked"):
        return ""
    text = "junk %d of %d checked (%s, normal %s)" % (q["junk"], q["checked"], benchmarks.fmt(q["share"], "pct"),
                                                      benchmarks.range_text("junk_share_max"))
    if q["flags"]:
        text += ": %s" % ", ".join("%s %d" % (FLAG_WORDS.get(f, f.replace("_", " ")), n) for f, n in q["flags"])
    if q.get("unchecked"):
        text += "; %d not checked" % q["unchecked"]
    return text


def quality_line(q: dict) -> str:
    """The junk share as a line of its own (the report's file)."""
    from inbound import benchmarks
    if not q.get("checked"):
        return ""
    text = "Lead quality: %d of %s checked %s junk (%s, normal %s)" % (
        q["junk"], _n(q["checked"], "lead"), "was" if q["junk"] == 1 else "were",
        benchmarks.fmt(q["share"], "pct"), benchmarks.range_text("junk_share_max"))
    if q["flags"]:
        text += ": %s" % ", ".join("%s %d" % (FLAG_WORDS.get(f, f.replace("_", " ")), n) for f, n in q["flags"])
    if q.get("unchecked"):
        text += "; %d not checked" % q["unchecked"]
    return text + "."


def normal_rows(roll: dict, market: str, stages_read: bool) -> list[dict]:
    """Each paid channel's cost per lead, qualified rate, lead to appointment and cost per contract beside
    its normal range. A verdict is given only where the sample carries it (20 leads, or 2 contracts for the
    cost per contract); the rates only when the leads' stages were read."""
    from inbound import benchmarks, roi
    out = []
    for key, word in BENCH_PREFIX.items():
        r = (roll.get("channels") or {}).get(key) or {}
        if not (r.get("leads") or r.get("spend")):
            continue
        enough = int(r.get("leads") or 0) >= roi.MIN_LEADS
        figures = [("cost per lead", "%s_cpl" % word, r.get("cpl"), enough)]
        if stages_read and r.get("leads"):
            figures += [("qualified", "qualified_rate_%s" % word, r.get("qualified_rate"), enough),
                        ("to an appointment", "lead_to_appointment_%s" % word, r.get("lead_to_appointment"), enough)]
        figures.append(("cost per contract", "%s_spend_per_contract" % word, r.get("cost_per_contract"),
                        int(r.get("contract") or 0) >= roi.MIN_CONTRACTS))
        for label, metric, value, judged in figures:
            if value is None:
                continue
            verdict, words = benchmarks.judge(metric, value, market)
            out.append({"channel": key, "label": label, "metric": metric, "value": value,
                        "normal": benchmarks.range_text(metric, market), "verdict": verdict if judged else "",
                        "words": words, "kind": (benchmarks.get(metric, market) or {}).get("kind", ""),
                        "unit": (benchmarks.get(metric, market) or {}).get("unit", ""),
                        "leads": int(r.get("leads") or 0), "contracts": int(r.get("contract") or 0)})
    return out


RATES_FROM = 5      # the scoreboard shows a channel's rates against normal from this many leads (the file always)


def normal_line(rows: list[dict]) -> str:
    """The rates and the cost per contract against normal, one clause a channel (the cost per lead sits on
    the Paid line already). A channel's rates show from RATES_FROM leads, since two leads swing a rate fifty
    points; the cost per contract shows once there is a contract."""
    from inbound import benchmarks
    by: dict = {}
    for x in rows:
        if x["label"] == "cost per lead":
            continue
        if x["unit"] == "pct" and int(x.get("leads") or 0) < RATES_FROM:
            continue
        val = benchmarks.fmt(x["value"], x["unit"])
        mark = {"low": ", under", "high": ", over"}.get(x["verdict"], "")
        text = ("%s %s" % (val, x["label"])) if x["unit"] == "pct" else ("%s a contract" % val)
        by.setdefault(x["channel"], []).append("%s (normal %s%s)" % (text, x["normal"], mark))
    if not by:
        return ""
    return "Against normal (industry figures, directional): %s." % "; ".join(
        "%s %s" % (_label(k), ", ".join(v)) for k, v in by.items())


def _cohort_month(now: datetime, days: int) -> str:
    """The newest lead month whose last day is `days` old."""
    from inbound import roi
    d = (now - timedelta(days=days)).date()
    m = roi.month_of(d)
    return m if roi.month_end(m) <= d else roi.month_of(d.replace(day=1) - timedelta(days=1))


def cohort(now: datetime, crm, deals: dict, *, qualified=None, max_reads: int = 40,
           spend_sources: dict | None = None, channel: str = "") -> dict:
    """The newest lead month old enough to read (roi.COHORT_DAYS): its spend, its leads' stages today, and what
    each contract and deal cost. {} when that month holds no lead and no spend."""
    from inbound import roi
    month = _cohort_month(now, roi.COHORT_DAYS)
    start = datetime.strptime(month + "-01", "%Y-%m-%d").replace(tzinfo=timezone.utc)
    end = datetime.combine(roi.month_end(month) + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    rows = window_leads(start, end)
    reads = {"n": 0, "max": int(max_reads), "skipped": 0, "failed": 0}
    leads = []
    for r in rows:
        try:
            stage = lead_stage(crm, r, reads, deals, qualified, max_age_hours=72)
        except budget.BudgetExhausted:
            stage = "lead"
            reads["skipped"] += 1
        leads.append({"received_at": r.get("received_at"), "stage": stage, "channel": r.get("channel") or "unknown"})
    spend = spend_by_month(month + "-01", (roi.month_end(month) + timedelta(days=1)).isoformat(), spend_sources)
    got = roi.cohorts(leads, spend, now, channel=channel)
    row = next((x for x in got if x["month"] == month), None)
    if not row or not (row["leads"] or row["spend"]):
        return {}
    row = dict(row)
    row["unread"] = reads["skipped"] + reads["failed"]
    return row


def cohort_table(now: datetime, crm, *, months: int = 12, max_reads: int = 150, pol=None,
                 spend_sources: dict | None = None) -> dict:
    """Every lead month in the last `months`, for every channel together and for each paid channel:
    {"total": rows, "google_ads": rows, "meta": rows, "unread": n, "reads": n}. A month younger than
    roi.COHORT_DAYS is listed with its costs blank (its leads are still in play)."""
    from inbound import roi
    start_month = roi.month_of((now - timedelta(days=31 * max(1, int(months)))).date())
    start = datetime.strptime(start_month + "-01", "%Y-%m-%d").replace(tzinfo=timezone.utc)
    rows = window_leads(start, now)
    deals = _deals()
    qual = qualified_statuses(pol)
    reads = {"n": 0, "max": int(max_reads), "skipped": 0, "failed": 0}
    leads, stopped = [], False
    for r in rows:
        stage = "lead"
        if not stopped:
            try:
                stage = lead_stage(crm, r, reads, deals, qual, max_age_hours=72)
            except budget.BudgetExhausted:
                stopped = True
        if stopped:
            reads["skipped"] += 1
        leads.append({"received_at": r.get("received_at"), "stage": stage, "channel": r.get("channel") or "unknown"})
    spend = spend_by_month(start_month + "-01", (now + timedelta(days=1)).date().isoformat(), spend_sources)
    out = {"total": roi.cohorts(leads, spend, now)}
    for key in BENCH_PREFIX:
        out[key] = roi.cohorts(leads, spend, now, channel=key)
    out["unread"] = reads["skipped"] + reads["failed"]
    out["reads"] = reads["n"]
    return out


def cohort_text(row: dict, market: str, fee=None) -> str:
    """The cohort line for the scoreboard: each cost with its normal in brackets, marked over once the month
    holds the 2 contracts (2 deals for the cost per deal) a verdict needs."""
    from inbound import benchmarks, roi
    if not row:
        return ""
    said = {}
    for word, metric, count, value in (("contract", "spend_per_contract", "contract", "cost_per_contract"),
                                       ("deal", "spend_per_closed_deal", "closed", "cost_per_deal")):
        normal = benchmarks.range_text(metric, market)
        if row.get(value) and int(row.get(count) or 0) >= roi.MIN_CONTRACTS:
            verdict = benchmarks.judge(metric, row[value], market)[0]
            normal += {"high": ", over", "low": ", under"}.get(verdict, "")
        said[word] = normal
    text = "Cohort, " + roi.cohort_line(row, normal=said)
    extra = []
    if row.get("cost_per_deal") and fee:
        verdict, words = benchmarks.profit_share(row["cost_per_deal"], fee)
        if verdict == "high":
            extra.append(words)
    if row.get("unread"):
        extra.append("%s not read, so they count as leads only" % _n(row["unread"], "lead"))
    return text + ("; %s" % "; ".join(extra) if extra else "") + "."


def build_report(days: int = 7, *, now: datetime | None = None, crm=None, pol=None, profile: dict | None = None,
                 max_reads: int = 60, spend_sources: dict | None = None, site_sources=None, fee_field: str = "",
                 target=None, clock_stage: str = "inbound_speed_to_lead", cohort_reads: int = 40,
                 with_cohort: bool = True) -> dict:
    """The inbound scoreboard for the last `days` days against the `days` before. Returns head, lines,
    problems, rows (one per channel, every channel listed), the rollup and the speed figures, and beside them
    what's normal for a market this size, the leads by seller avatar, the lead quality check and the newest
    lead month old enough to read as a cohort."""
    from inbound import benchmarks, intake, roi
    now = now or datetime.now(timezone.utc)
    since, prev_since = now - timedelta(days=days), now - timedelta(days=2 * days)
    prof = profile if profile is not None else _profile()
    market = benchmarks.market_for(prof)
    qual = qualified_statuses(pol)
    cur, prev = window_leads(since, now), window_leads(prev_since, since)
    reads = {"n": 0, "max": int(max_reads), "skipped": 0, "failed": 0}
    deals = _deals()
    problems, stopped, unread = [], False, 0
    for r in cur:
        before = reads["skipped"] + reads["failed"]
        try:
            r["stage"] = lead_stage(crm, r, reads, deals, qual) if not stopped else "lead"
        except budget.BudgetExhausted as exc:
            stopped = True
            r["stage"] = "lead"
            problems.append("stopped reading the leads' records early: %s" % exc)
        if stopped or reads["skipped"] + reads["failed"] > before:
            unread += 1
        r["fee"] = _fee(crm, r["record_uuid"], fee_field) if r["stage"] == "closed" else 0.0
    # The rates against normal need the leads' stages: never on a box without DataSift, or with leads unread.
    stages_read = crm is not None and unread == 0
    if reads.get("failed"):
        problems.append("could not read the record of %s, so they count as leads only" % _n(reads["failed"], "inbound lead"))
    until_day = (now + timedelta(days=1)).date().isoformat()
    usd, claimed, snap_days = spend(since.date().isoformat(), until_day, spend_sources)
    roll = roi.rollup([{"channel": r.get("channel") or "unknown", "stage": r.get("stage") or "lead",
                        "fee": r.get("fee") or 0} for r in cur], usd)
    tgt = target or ((prof or {}).get("ads") or {}).get("target_cost_per_contract")
    try:
        tgt = float(tgt) if tgt not in (None, "") else None
    except (TypeError, ValueError):
        tgt = None
    recs = [_name_line(x) for x in roi.recommend(roll, tgt)]
    cst = (getattr(pol, "stages", None) or {}).get(clock_stage) if pol is not None else None
    win = window_of(cst, pol)
    try:
        sp = speed(cur, crm, reads, now, win)
    except budget.BudgetExhausted as exc:
        sp = {"called": 0, "never": 0, "on_call": 0, "median": None, "slowest": None}
        problems.append("stopped reading the call log early: %s" % exc)
    by_now = Counter(r.get("channel") or "unknown" for r in cur)
    by_prev = Counter(r.get("channel") or "unknown" for r in prev)
    total_usd = sum(usd.values())
    t = roll["total"]
    head = "Inbound, last %d days: %s from %s, %s spent, %s, %s." % (
        days, _n(len(cur), "lead"), _n(len(by_now), "channel"), _money(total_usd),
        _n(t["appointment"], "appointment"), _n(t["contract"], "contract"))
    lines = []
    q = quality(cur)
    if cur:
        qc = quality_clause(q)
        lines.append("By channel: %s%s." % (", ".join("%s %d" % (_label(k), n) for k, n in by_now.most_common()),
                                            ("; %s" % qc) if qc else ""))
    paid = []
    for key, amount in sorted(usd.items(), key=lambda kv: -kv[1]):
        row = roll["channels"].get(key) or {}
        cl = claimed.get(key)
        normal = benchmarks.range_text("%s_cpl" % BENCH_PREFIX[key], market) if key in BENCH_PREFIX else ""
        paid.append("%s %s spent, %s%s%s" % (
            _label(key), _money(amount), _n(int(row.get("leads") or 0), "lead"),
            (", %s a lead%s" % (_money(row["cpl"]), (" (normal %s)" % normal) if normal else "")) if row.get("cpl") else "",
            ("; the platform claims %d" % round(cl)) if cl is not None and round(cl) != int(row.get("leads") or 0) else ""))
    if paid:
        lines.append("Paid: %s." % "; ".join(paid))
    normals = normal_rows(roll, market, stages_read)
    n_line = normal_line(normals)
    if n_line:
        lines.append(n_line)
    lines += _rec_lines(roll, recs)[:3]
    s_line = speed_line(sp)
    if s_line:
        lines.append(s_line)
    tied = avatar_spend(since.date().isoformat(), until_day, spend_sources)
    avatars = avatar_rows(cur, tied, stages_read)
    a_line = avatar_line(avatars, stages_read)
    if a_line:
        lines.append(a_line)
    coh = {}
    if with_cohort:
        try:
            coh = cohort(now, crm, deals, qualified=qual, max_reads=cohort_reads, spend_sources=spend_sources)
        except Exception as exc:  # noqa: BLE001  (an unreadable cohort is said, never fatal to the scoreboard)
            problems.append("could not read the cohort month (%s)" % str(exc)[:100])
    c_line = cohort_text(coh, market, ((prof or {}).get("ads") or {}).get("average_fee"))
    if c_line:
        lines.append(c_line)
    delta = len(cur) - len(prev)
    moved = sorted(((k, by_now.get(k, 0) - by_prev.get(k, 0)) for k in set(by_now) | set(by_prev)),
                   key=lambda kv: -abs(kv[1]))
    change = "Changed: %s, %s on the %d days before (%d)" % (
        _n(len(cur), "lead"), ("up %d" % delta) if delta > 0 else ("down %d" % -delta) if delta < 0 else "level",
        days, len(prev))
    if moved and moved[0][1]:
        k, dv = moved[0]
        change += "; %s %d (was %d)" % (_label(k), by_now.get(k, 0), by_prev.get(k, 0))
    lines.append(change + ".")
    lines.append("Next: %s" % _next(cur, sp, recs, usd, snap_days, prof, q))
    lines += grid_lines(since) + review_lines(since) + site_lines(site_sources)
    if not prof or not (prof.get("business") or {}).get("name"):
        problems.append("the business profile does not exist yet (INBOUND_PROFILE_JSON on the box, or "
                        "config/inbound_profile.json), so channels are reported and not judged against a target")
    rows = []
    for key in list(intake.DETAILS):
        r = roll["channels"].get(key)
        rows.append(_row(key, r))
    for key, r in roll["channels"].items():
        if key not in intake.DETAILS:
            rows.append(_row(key, r))
    return {"head": head, "lines": lines, "problems": problems, "rows": rows, "leads": len(cur), "prev_leads": len(prev),
            "spend": round(total_usd, 2), "spend_by_channel": usd, "claimed": claimed, "snapshot_days": snap_days,
            "roll": roll, "recommend": recs, "speed": sp, "days": days, "reads": reads,
            "since": _z(since), "until": _z(now), "market": market, "normal": normals, "avatars": avatars,
            "avatar_spend": tied, "quality": q, "cohort": coh, "stages_read": stages_read}


def _row(key: str, r: dict | None) -> dict:
    r = r or {}
    return {"channel": _label(key), "key": key, "leads": int(r.get("leads") or 0),
            "qualified": int(r.get("qualified") or 0),
            "appointments": int(r.get("appointment") or 0), "offers": int(r.get("offer") or 0),
            "contracts": int(r.get("contract") or 0), "closed": int(r.get("closed") or 0),
            "spend": round(float(r.get("spend") or 0), 2), "cost_per_lead": r.get("cpl"),
            "cost_per_qualified": r.get("cost_per_qualified"),
            "cost_per_contract": r.get("cost_per_contract"), "cost_per_deal": r.get("cost_per_deal"),
            "lead_to_contract_pct": r.get("lead_to_contract"), "qualified_pct": r.get("qualified_rate")}


def _name_line(text: str) -> str:
    """roi names its own channels; a detail key it does not know reads as its label."""
    from inbound import intake
    head, _sep, rest = str(text).partition(":")
    key = head.strip()
    return "%s:%s" % (intake.detail_label(key), rest) if key in intake.DETAILS and key not in (
        "google_ads", "microsoft_ads", "meta") else text


def _rec_lines(roll: dict, recs: list[str]) -> list[str]:
    """The advice for the scoreboard: every paid channel too small to judge in one line (the Paid line carries
    their figures), then each judged channel's advice as roi.recommend wrote it."""
    from inbound import roi
    few = []
    for ch, r in sorted((roll.get("channels") or {}).items(), key=lambda kv: -float(kv[1].get("spend") or 0)):
        if not r.get("spend"):
            continue
        if int(r.get("leads") or 0) < roi.MIN_LEADS and int(r.get("contract") or 0) < roi.MIN_CONTRACTS:
            bits = [_n(int(r.get("leads") or 0), "lead")] + ([_n(int(r["contract"]), "contract")] if r.get("contract") else [])
            few.append("%s with %s" % (_label(ch), " and ".join(bits)))
    out = []
    if few:
        out.append("Too few to judge yet (a channel is judged at %d leads or %d contracts): %s." % (
            roi.MIN_LEADS, roi.MIN_CONTRACTS, ", ".join(few)))
    return out + [x for x in recs if "too few to judge" not in x]


def _next(cur: list, sp: dict, recs: list, usd: dict, snap_days: dict, prof: dict, q: dict | None = None) -> str:
    """The one thing to do next, in order of what costs the most to leave."""
    from inbound import benchmarks
    if sp.get("never"):
        return "call back the %s that never got a call; the inbound clock names each one." % _n(sp["never"], "inbound lead")
    if (sp.get("called") or 0) >= 3 and benchmarks.judge("speed_to_dial_minutes", sp.get("median"))[0] == "high":
        return ("the middle lead waited %s for a first call against a normal %s: call each inbound lead the minute "
                "it lands, since a seller who reached out is calling others too." % (
                    _mins(sp["median"]), benchmarks.range_text("speed_to_dial_minutes")))
    cut = next((x for x in recs if "cut or fix" in x or "check lead quality" in x), "")
    if cut:
        return cut
    q = q or {}
    if (q.get("checked") or 0) >= 10 and benchmarks.judge("junk_share_max", q.get("share"))[0] == "high":
        top = FLAG_WORDS.get(q["flags"][0][0], q["flags"][0][0].replace("_", " ")) if q.get("flags") else ""
        return ("%s of the checked leads were junk (normal %s)%s: fix what lets them in before buying more." % (
            benchmarks.fmt(q["share"], "pct"), benchmarks.range_text("junk_share_max"),
            (", most often %s" % top) if top else ""))
    ads = (prof or {}).get("ads") or {}
    if (ads.get("google_customer_id") and not snap_days.get("google_ads")) or (ads.get("meta_ad_account") and not snap_days.get("meta")):
        return "no ad spend was recorded for the window; Penn's daily ads watch keeps it, so check that it runs."
    unknown = sum(1 for r in cur if (r.get("channel") or "unknown") in ("unknown", "website"))
    if cur and unknown * 4 > len(cur):
        return ("%d of %s came with no source; keep the click id and UTM tags in hidden fields on every form."
                % (unknown, _n(len(cur), "lead")))
    try:
        from inbound import profile as p
        missing = p.doctor(prof or {})
    except Exception:  # noqa: BLE001
        missing = []
    if missing:
        piece, blocks = missing[0]
        return "set %s in the business profile (it blocks %s)." % (piece, blocks)
    room = next((x for x in recs if "room to add" in x), "")
    if room:
        return room
    return "keep the course; nothing in the numbers asks for a change yet."


def run_inboundreport(ctx) -> None:
    st = ctx.stage
    if st.get("sync", True):
        try:
            from .leadclock import sync_logs
            if not sync_logs(ctx, ("calls",)):
                ctx.out.problem("the call log is behind, so speed to lead may read slow this week")
        except budget.BudgetExhausted:
            raise
        except Exception as exc:  # noqa: BLE001
            ctx.out.problem("could not refresh the call log before the scoreboard (%s)" % str(exc)[:100])
    rep = build_report(days=int(st.get("days", 7)), now=ctx.now, crm=ctx.crm, pol=ctx.policy,
                       max_reads=int(st.get("max_reads", 60)), spend_sources=st.get("spend_sources") or None,
                       site_sources=st.get("site_sources") or None, fee_field=str(st.get("fee_field") or ""),
                       target=st.get("target_cost_per_contract"),
                       clock_stage=str(st.get("clock_stage") or "inbound_speed_to_lead"),
                       cohort_reads=int(st.get("cohort_reads", 40)), with_cohort=bool(st.get("cohort", True)))
    ctx.out.found = rep["leads"]
    ctx.out.head = rep["head"]
    lines = list(rep["lines"])
    # A stage posts at most stages.MAX_LINES lines. A busy week (three rank grid keywords, advice on two
    # judged channels) can run past it, so the whole scoreboard is kept as a file beside the post and a cut
    # post says where the rest is, instead of losing the last line to "...".
    saved = _save_scoreboard(rep, ctx)
    from .stages import MAX_LINES
    if len(lines) > MAX_LINES and saved:
        lines = lines[:MAX_LINES - 1] + ["the full scoreboard (%d lines) is in %s" % (len(rep["lines"]), saved)]
    for ln in lines:
        ctx.out.line(ln)
    for p in rep["problems"]:
        ctx.out.problem(p)


def _save_scoreboard(rep: dict, ctx) -> str:
    """The whole scoreboard as a file in this run's folder (the brain serves it by a signed link); '' if not."""
    try:
        day = (ctx.now or datetime.now(timezone.utc)).date().isoformat()
        run_dir = config.RUNS_DIR / ("inbound-scoreboard-%s" % day)
        files = run_dir / "files"
        files.mkdir(parents=True, exist_ok=True)
        name = "inbound_scoreboard_%s.md" % day
        body = ["# " + str(rep.get("head") or "Inbound scoreboard"), ""]
        body += ["- %s" % ln for ln in rep.get("lines") or []]
        if rep.get("problems"):
            body += ["", "## To fix", ""] + ["- %s" % p for p in rep["problems"]]
        (files / name).write_bytes(("\n".join(body) + "\n").encode("utf-8"))
        ctx.out.run_dir = str(run_dir)
        return name
    except Exception as exc:  # noqa: BLE001  (the post still goes out without the file)
        log.warning("could not save the inbound scoreboard file: %s", exc)
        return ""


# ---------------------------------------------------------------------- the seller avatars (builder A's module, guarded)
# Fallbacks so the report and the budget still read while inbound.avatars is not on the box: the ids, the
# default launch order and the short names, exactly as the shared contract fixes them.
AVATAR_ORDER = ("inherited", "repairs", "landlord", "vacant", "moving", "coowned", "deadline")
AVATAR_NAMES = {"inherited": "Inherited house", "landlord": "Rental with tenants", "repairs": "Needs work",
                "moving": "Moving on", "vacant": "Empty house", "coowned": "Co-owned house",
                "deadline": "A date to sell by", "general": "General"}


def _avatars_module():
    try:
        from inbound import avatars
        return avatars
    except Exception:  # noqa: BLE001  (not installed yet, or mid-edit: the fallbacks stand)
        return None


def avatar_names() -> dict:
    """id -> short name, "general" included."""
    mod = _avatars_module()
    if mod is not None:
        try:
            got = dict(mod.names())
            if got:
                return got
        except Exception:  # noqa: BLE001
            pass
    return dict(AVATAR_NAMES)


def avatar_name(avatar_id: str) -> str:
    names = avatar_names()
    return names.get(str(avatar_id or ""), names.get("general", "General"))


def ranked_avatars(sizing: dict | None = None) -> list[str]:
    """The launch order: avatars.ranked(sizing), else the largest sizing share first (ties and ids with no
    share in the default order)."""
    mod = _avatars_module()
    if mod is not None:
        try:
            got = [str(x) for x in mod.ranked(sizing)]
            if got:
                return got
        except Exception:  # noqa: BLE001
            pass
    shares = (sizing or {}).get("shares") if isinstance(sizing, dict) else None
    shares = shares if isinstance(shares, dict) else {}
    have = [a for a in AVATAR_ORDER if isinstance(shares.get(a), (int, float)) and not isinstance(shares.get(a), bool)]
    have.sort(key=lambda a: (-float(shares[a]), AVATAR_ORDER.index(a)))
    return have + [a for a in AVATAR_ORDER if a not in have]


def load_sizing() -> dict | None:
    """The newest seller seed sizing (builder D's sellerseed.load_sizing), or None."""
    try:
        from inbound import sellerseed
        got = sellerseed.load_sizing()
    except Exception:  # noqa: BLE001  (no seller seed module or file yet)
        return None
    return got if isinstance(got, dict) and got else None


def sizing_note(sizing: dict | None) -> str:
    """Where a launch order came from, in words."""
    shares = (sizing or {}).get("shares") if isinstance(sizing, dict) else None
    if not isinstance(shares, dict) or not shares:
        return "the default order; a seller seed ranks them for this market"
    n = 0
    for k in ("readable", "sample"):
        v = sizing.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            n = int(v)
            break
    county = str(sizing.get("county") or "").strip()
    place = (" in %s" % county) if county and not county.replace("-", "").isdigit() else ""
    return ("ranked from %s%s" % (_n(n, "investor purchase"), place)) if n else ("ranked by a seller seed%s" % place)


# ---------------------------------------------------------------------- helpers Nova's workflows share
def period_days(text, default: int) -> int:
    """A period as days: "7d", "30", "2w", "3m" (a month is 30 days); empty or unreadable is the default."""
    t = str(text or "").strip().lower()
    if not t:
        return default
    m = re.match(r"^(\d{1,3})\s*(d|days?|w|wks?|weeks?|m|mos?|months?)?$", t)
    if not m:
        return default
    unit = (m.group(2) or "d")[0]
    return max(1, min(365, int(m.group(1)) * (7 if unit == "w" else 30 if unit == "m" else 1)))


def crm_or_none(injected=None):
    """The budgeted Open API key client, or None when this box has no DataSift key (the reports still read
    the inbound history; every lead then counts as a lead only)."""
    if injected is not None:
        return injected
    try:
        from .crm import CRM
        return CRM()
    except Exception:  # noqa: BLE001
        return None


def policy_or_none():
    try:
        from . import policy
        return policy.load()
    except Exception:  # noqa: BLE001  (a playbook that does not load: the defaults stand)
        return None


def write_csv(path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["empty"])
        w.writeheader()
        for r in rows:
            w.writerow(r)


def report_markdown(rep: dict, title: str) -> str:
    """The scoreboard as a page: the head, every line, the problems, and the full channel table."""
    out = ["# %s" % title, "", rep["head"], ""] + ["- %s" % x for x in rep["lines"]]
    if rep.get("problems"):
        out += ["", "## Problems", ""] + ["- %s" % x for x in rep["problems"]]
    out += ["", "## Every channel, %s to %s" % (rep["since"][:10], rep["until"][:10]), "",
            "| Channel | Leads | Appointments | Contracts | Closed | Spend | Per lead | Per contract |",
            "|---|---|---|---|---|---|---|---|"]
    for r in rep["rows"]:
        out.append("| %s | %d | %d | %d | %d | %s | %s | %s |" % (
            r["channel"], r["leads"], r["appointments"], r["contracts"], r["closed"], _money(r["spend"]),
            _money(r["cost_per_lead"]) if r["cost_per_lead"] else "", _money(r["cost_per_contract"]) if r["cost_per_contract"] else ""))
    if rep.get("avatars"):
        out += ["", "## By seller avatar", "", "| Avatar | Leads | Qualified | Spend tied | Per qualified lead |",
                "|---|---|---|---|---|"]
        for c in rep["avatars"]:
            out.append("| %s | %d | %s | %s | %s |" % (
                c["name"], c["leads"], c["qualified"] if rep.get("stages_read") else "not read",
                _money(c["spend"]) if c.get("spend") else "not tied",
                _money(c["cost_per_qualified"]) if c.get("cost_per_qualified") else ""))
    ql = quality_line(rep.get("quality") or {})
    if ql:
        out += ["", "## Lead quality", "", ql]
    if rep.get("normal"):
        from inbound import benchmarks
        out += ["", "## Against normal, for %s" % benchmarks.market_words(rep.get("market") or "mid"), "",
                "| Channel | Figure | Yours | Normal | Kind |", "|---|---|---|---|---|"]
        for x in rep["normal"]:
            out.append("| %s | %s | %s | %s%s | %s |" % (
                _label(x["channel"]), x["label"], benchmarks.fmt(x["value"], x["unit"]), x["normal"],
                {"low": " (under)", "high": " (over)"}.get(x["verdict"], ""), x["kind"]))
        out += ["", "Normal ranges: %s. A verdict shows only past 20 leads (2 contracts for the cost per contract)."
                % benchmarks.CAVEAT]
    if rep.get("cohort"):
        out += ["", "## Cohort", "", cohort_text(rep["cohort"], rep.get("market") or "mid")]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------- the playbook checker
def block_problems(st) -> list[str]:
    """What is wrong with a block, in the playbook checker's words. A near miss of a setting is refused
    (a mistyped alert_minutes would read as the default); the generic keys every stage takes pass."""
    sid = getattr(st, "id", "") or "this stage"
    kind = getattr(st, "kind", "")
    params = dict(getattr(st, "params", {}) or {})
    known = CLOCK_KNOWN if kind == "inboundclock" else REPORT_KNOWN
    out: list[str] = []

    def say(text: str) -> None:
        out.append("stage %s: %s" % (sid, text))

    for k in params:
        if k in known or k in GENERIC:
            continue
        near = difflib.get_close_matches(k, sorted(known | GENERIC), n=1, cutoff=0.8)
        if near:
            say("%r is not a setting; did you mean %s?" % (k, near[0]))

    def number(key: str, lo: float, hi: float) -> None:
        v = params.get(key)
        if v is None:
            return
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            say("%s must be a number from %g to %g" % (key, lo, hi))

    if kind == "inboundclock":
        number("alert_minutes", 1, 240)
        number("window_hours", 1, 336)
        number("max_reads", 0, 500)
        number("max_lines", 1, 50)
        if "hours" in params and _hours(params["hours"]) is None:
            say("hours must read like 08:00-20:00")
        if "days" in params and _days(params["days"]) is None:
            say("days must list day names (Mon to Sun)")
        if "defer_to" in params and not isinstance(params["defer_to"], str):
            say("defer_to names a stage id (speed_to_lead), or is empty")
    else:
        number("days", 1, 92)
        number("max_reads", 0, 500)
        number("top", 1, 20)
        number("cohort_reads", 0, 300)
        if "cohort" in params and not isinstance(params["cohort"], bool):
            say("cohort is true or false (the newest lead month old enough to read, on the scoreboard)")
        sp = params.get("spend_sources")
        if sp is not None and (not isinstance(sp, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in sp.items())):
            say("spend_sources maps a history snapshot source to a channel (google_ads: google_ads)")
        ss = params.get("site_sources")
        if ss is not None and (not isinstance(ss, (list, tuple)) or not all(isinstance(x, str) for x in ss)):
            say("site_sources lists history snapshot sources (site_health)")
        if "fee_field" in params and not isinstance(params["fee_field"], str):
            say("fee_field names the custom field that holds a closed deal's fee")
    if "sync" in params and not isinstance(params["sync"], bool):
        say("sync is true or false")
    return out
