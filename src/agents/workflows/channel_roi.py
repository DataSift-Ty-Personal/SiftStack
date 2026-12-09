"""channel_roi: what each inbound channel costs per lead, appointment, contract and deal (Nova's workflow).

The CRM's own stages for the leads the inbound history credited to each channel (closed deals from the
closings the brain records, never a Sold status), the ad spend Penn's daily ads watch keeps, rolled up by
roi.rollup, with advice from roi.recommend only where the sample can carry it: a channel with fewer than
20 leads and fewer than 2 contracts is reported and never judged, and the line says what it needs.

Beside each paid channel's cost per lead and per contract, the normal range for a market this size
(inbound/benchmarks.py, industry figures that the install's own replace after 20 leads), and the leads by seller
avatar with the cost per qualified lead where an ad set or ad group name ties spend to the avatar.

With the input cohort set to yes, the cohort view: each lead month of the last year, a month's spend divided
by the contracts and deals that month's leads went on to reach, read once the month is 120 days old, for
every channel together and for Google Ads and Meta apart; and, once the ready months hold two closings, the
share of each stage that went on to close (what the profile's ads.stage_close_rates can be set from).

Read only and free. Money is the truth: the platforms' own conversion counts are shown beside the CRM's
for a sanity check, never used to judge a channel.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .. import config, slack, store

CRM = None              # the selftest injects a fake; otherwise the budgeted Open API key client
NOW = None              # the selftest pins the clock; otherwise the window ends now
NAME = "channel_roi"
YES = ("yes", "y", "true", "1", "on", "cohort", "cohorts")
BENCH = {"google_ads": "google", "meta": "meta"}


def _folder(task: dict):
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _money(v) -> str:
    return "$" + "{:,.0f}".format(float(v or 0))


def _n(count: int, word: str) -> str:
    return "%d %s%s" % (count, word, "" if count == 1 else "s")


def channel_line(r: dict, market: str = "mid") -> str:
    from inbound import benchmarks
    bits = ["%d lead%s" % (r["leads"], "" if r["leads"] == 1 else "s")]
    for key, word in (("appointments", "appointment"), ("contracts", "contract"), ("closed", "deal")):
        if r[key]:
            bits.append("%d %s%s" % (r[key], word, "" if r[key] == 1 else "s"))
    if r["spend"]:
        bits.append("%s spent" % _money(r["spend"]))
    word = BENCH.get(r.get("key") or "")
    normal = {"cost_per_lead": "%s_cpl" % word, "cost_per_contract": "%s_spend_per_contract" % word} if word else {}
    for key, said in (("cost_per_lead", "a lead"), ("cost_per_contract", "a contract"), ("cost_per_deal", "a deal")):
        if r.get(key):
            rng = benchmarks.range_text(normal[key], market) if key in normal else ""
            bits.append("%s %s%s" % (_money(r[key]), said, (" (normal %s)" % rng) if rng else ""))
    return "%s: %s" % (r["channel"], ", ".join(bits))


def _yes(v) -> bool:
    return str(v or "").strip().lower() in YES


def cohort_lines(table: dict, market: str = "mid", show: int = 6) -> list[str]:
    """The cohort view in a few lines: every ready month newest first, the newest month by channel, and the
    measured close rates once the ready months hold two closings."""
    from inbound import benchmarks, roi
    total = table.get("total") or []
    ready = [r for r in total if r["ready"] and (r["leads"] or r["spend"])]
    if not ready:
        waiting = [r for r in total if not r["ready"] and (r["leads"] or r["spend"])]
        if waiting:
            first = waiting[0]
            return ["Cohorts: no lead month is %d days old yet; %s reads on %s." % (
                roi.COHORT_DAYS, first["name"], first["ready_on"])]
        return ["Cohorts: no inbound lead or ad spend in the last year to read."]
    lines = ["Cohorts, a month's spend divided by the contracts and deals that month's leads went on to reach, "
             "read at %d days (normal %s a contract):" % (roi.COHORT_DAYS, benchmarks.range_text("spend_per_contract", market))]
    for r in list(reversed(ready))[:show]:
        lines.append(roi.cohort_line(r).replace(" leads, read at %d days" % roi.COHORT_DAYS, ""))
    newest = ready[-1]["month"]
    parts = []
    for key, label in (("google_ads", "Google Ads"), ("meta", "Meta")):
        row = next((x for x in table.get(key) or [] if x["month"] == newest), None)
        if not row or not (row["leads"] or row["spend"]):
            continue
        word = BENCH[key]
        if row.get("cost_per_contract"):
            parts.append("%s %s a contract (normal %s)" % (label, _money(row["cost_per_contract"]),
                                                          benchmarks.range_text("%s_spend_per_contract" % word, market)))
        elif row.get("spend"):
            parts.append("%s %s spent, %s, no contract" % (label, _money(row["spend"]), _n(row["leads"], "lead")))
        else:
            parts.append("%s %s and no spend recorded" % (label, _n(row["leads"], "lead")))
    if parts:
        lines.append("%s by channel: %s." % (roi.month_name(newest), "; ".join(parts)))
    deals = sum(r["closed"] for r in ready)
    if deals >= roi.MIN_CONTRACTS:
        rates = roi.close_rates(ready)
        said = ["%s of %s" % (benchmarks.fmt(100 * v, "pct"), w) for k, w in (
            ("qualified", "qualified leads"), ("appointment", "appointments"), ("offer", "offers"),
            ("contract", "contracts")) for v in [rates.get(k)] if v is not None]
        if said:
            lines.append("Of the ready months' leads, the share that closed: %s (each lead's stage today, so these "
                         "read high; set ads.stage_close_rates from them only after a look)." % ", ".join(said))
    if table.get("unread"):
        lines.append("%s could not be read this time, so they count as leads only." % _n(table["unread"], "lead"))
    return lines


def run(task: dict) -> dict:
    from inbound import benchmarks
    from inbound import profile as prof_mod
    from ..autopilot import inbound_nova as nova
    inputs = store.payload_of(task).get("inputs") or {}
    days = nova.period_days(inputs.get("period"), 90)
    folder = _folder(task)
    crm = nova.crm_or_none(CRM)
    prof = prof_mod.load()
    market = benchmarks.market_for(prof)
    pol = nova.policy_or_none()
    want_cohort = _yes(inputs.get("cohort"))
    rep = nova.build_report(days, now=NOW, crm=crm, pol=pol, profile=prof, max_reads=150, with_cohort=False)
    shown = [r for r in rep["rows"] if r["leads"] or r["spend"]]
    stem = "Channel_ROI_%dd_%s" % (days, datetime.now().strftime("%Y%m%d"))
    nova.write_csv(folder / "files" / ("%s.csv" % stem), rep["rows"])
    files = ["%s.csv" % stem]
    table, c_lines = {}, []
    if want_cohort:
        table = nova.cohort_table(NOW or datetime.now(timezone.utc), crm, months=max(12, days // 30 + 1), pol=pol)
        c_lines = cohort_lines(table, market)
        rows = [dict(r, channel="All channels") for r in table["total"]]
        for key, label in (("google_ads", "Google Ads"), ("meta", "Meta")):
            rows += [dict(r, channel=label) for r in table.get(key) or [] if r["leads"] or r["spend"]]
        cstem = "Channel_Cohorts_%s" % datetime.now().strftime("%Y%m%d")
        nova.write_csv(folder / "files" / ("%s.csv" % cstem), rows)
        files.append("%s.csv" % cstem)
    target = ((prof or {}).get("ads") or {}).get("target_cost_per_contract")
    notes = []
    if crm is None:
        notes.append("DataSift is not connected on this box, so every lead counts as a lead only")
    if not target:
        notes.append("no target cost per contract in the profile (ads.target_cost_per_contract), so channels are "
                     "compared with no target")
    return {"ok": True, "days": days, "leads": rep["leads"], "spend": rep["spend"], "rows": shown,
            "total": rep["roll"]["total"], "recommend": rep["recommend"], "claimed": rep["claimed"],
            "notes": notes, "problems": rep["problems"], "files": files, "run_dir": str(folder),
            "market": market, "cohort": want_cohort, "cohort_lines": c_lines, "cohorts": table,
            "avatar_line": nova.avatar_line(rep["avatars"], rep["stages_read"])}


def render(task: dict, result: dict) -> str:
    from inbound import benchmarks
    t = result.get("total") or {}
    market = result.get("market") or "mid"
    lines = ["Cost by channel, last %d days: %d inbound lead%s, %s spent, %d contract%s, %d deal%s." % (
        result.get("days") or 0, result.get("leads") or 0, "" if result.get("leads") == 1 else "s",
        _money(result.get("spend")), t.get("contract") or 0, "" if t.get("contract") == 1 else "s",
        t.get("closed") or 0, "" if t.get("closed") == 1 else "s")]
    rows = result.get("rows") or []
    if not rows:
        lines.append("No inbound lead and no ad spend in the window yet.")
    for r in rows[:12]:
        lines.append(channel_line(r, market))
    if any(r.get("key") in BENCH for r in rows):
        lines.append("Normal ranges are for %s: %s." % (benchmarks.market_words(market), benchmarks.CAVEAT))
    if result.get("avatar_line"):
        lines.append(result["avatar_line"])
    lines += list(result.get("recommend") or [])
    lines += list(result.get("cohort_lines") or [])
    for n in result.get("notes") or []:
        lines.append("Note: %s." % n)
    for p in (result.get("problems") or [])[:2]:
        lines.append("Problem: %s." % p.rstrip("."))
    links = [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]
    shown = [("%s: %s" % (n, u)) if u else n for n, u in links]
    if shown:
        lines.append("Every channel, including the ones with no leads%s: %s" % (
            ", and every cohort month" if result.get("cohort") else "", "; ".join(shown)))
    return "\n".join(lines)
