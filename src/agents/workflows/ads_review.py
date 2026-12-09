"""ads_review: how the ads are doing over the last N days (Penn's workflow, team/roster.yaml).

From Google Ads and Meta when they are connected (inbound/gads.py, inbound/meta.py), or from a report someone
posts in the thread (a Google Ads search terms or campaign export, a Meta Ads Manager export, as CSV):
  * spend, leads and cost per lead by campaign, as each platform counts them;
  * cost per lead as the CRM counts them: the inbound leads Nova credited to that platform (inbound.history),
    because a platform's own lead count includes junk and is not what the business is judged on;
  * search terms worth a negative (inbound.keywords.suggest_negatives), disapproved ads, campaigns switched on
    but not serving or held back by budget;
  * on Meta, each ad judged by the kill and scale rules (inbound/metaspec.py): an opening that is not working,
    creative people have seen too often, an ad set that has spent three target costs per lead with nothing;
  * each Meta micro setup (one ad set) judged on its cost per QUALIFIED lead, with the budget it should move to
    (the watch stage stages that change for a person to release; this review only says it);
  * the Google bidding step the account has earned, the Meta goal its lead volume supports, and the share of
    leads carrying each match key (inbound.bidding, inbound.tracking).

Read only and free: nothing is changed in an ad account. A negative worth adding goes through the weekly
search term check (stage inbound_search_terms), which stages it for a person to release.
"""
from __future__ import annotations

import csv
import io
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .. import config, slack, store

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import gads, history, keywords, meta, metaspec  # noqa: E402
from inbound import profile as profile_mod  # noqa: E402

NAME = "ads_review"
PROFILE = None
FILES = None        # (task, workspace) -> rows shaped like attachments.fetch_for_turn; the selftest sets it
JUNK = re.compile(r"dup|spam|junk|test|reject|agent|not a seller", re.I)


def _profile() -> dict:
    return PROFILE if PROFILE is not None else profile_mod.load()


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _tz() -> ZoneInfo:
    try:
        from ..autopilot import policy
        return ZoneInfo(policy.load().tz)
    except Exception:  # noqa: BLE001  (no playbook on this install: the business clock's default)
        return ZoneInfo(os.environ.get("AGENTS_KPI_TZ") or "America/New_York")


def days_of(text) -> int:
    m = re.search(r"\d+", str(text or ""))
    return max(1, min(90, int(m.group(0)))) if m else 7


def _money(v) -> str:
    v = float(v or 0)
    return "$" + ("{:,.2f}".format(v) if v < 100 else "{:,.0f}".format(v))


def crm_leads(start: date, end: date) -> dict[str, int]:
    """Inbound leads Nova credited to each channel in the window, junk left out."""
    out: dict[str, int] = {}
    for l in history.leads_since(start.isoformat()):
        if str(l.get("received_at") or "")[:10] > end.isoformat():
            continue
        if JUNK.search(str(l.get("status") or "")):
            continue
        out[l.get("channel") or "unknown"] = out.get(l.get("channel") or "unknown", 0) + 1
    return out


# ---------------------------------------------------------------------- from the APIs
def google_review(p: dict, start: date, end: date) -> dict:
    ads = gads.client(p)
    if not ads.ready():
        return {"connected": False, "missing": ads.missing()}
    out = {"connected": True, "platform": "Google", "lines": [], "findings": [], "negatives": [], "campaigns": []}
    try:
        rows = gads.campaign_report(ads, start.isoformat(), end.isoformat())
    except gads.AdsError as exc:
        return dict(out, problem="could not read Google Ads (%s)" % str(exc)[:200])
    out["totals"] = gads.totals(rows)
    since30 = (end - timedelta(days=29)).isoformat()
    try:
        rows30 = rows if start.isoformat() <= since30 else gads.campaign_report(ads, since30, end.isoformat())
        out["last30"] = gads.totals([r for r in rows30 if r["day"] >= since30])
    except gads.AdsError:
        out["last30"] = None
    camps: dict[str, list] = {}
    for r in rows:
        camps.setdefault(r["campaign"], []).append(r)
    out["campaigns"] = sorted(((c, gads.totals(rs)) for c, rs in camps.items()), key=lambda kv: -kv[1]["cost"])
    try:
        terms = gads.search_terms(ads, start.isoformat(), end.isoformat())
        out["negatives"] = keywords.suggest_negatives(terms)
    except gads.AdsError as exc:
        out["findings"].append("the search terms could not be read (%s)" % str(exc)[:120])
    try:
        for a in gads.disapproved(gads.ads_policy(ads)):
            out["findings"].append("Google disapproved an ad in %s (%s)" % (
                a["campaign"], ", ".join(a["topics"]).lower().replace("_", " ") or "no reason given"))
        out["findings"] += gads.serving_problems(gads.campaign_health(ads))
    except gads.AdsError as exc:
        out["findings"].append("the ads' policy status could not be read (%s)" % str(exc)[:120])
    return out


def meta_review(p: dict, start: date, end: date, days: int) -> dict:
    graph = meta.client()
    account = meta.account_id((p.get("ads") or {}).get("meta_ad_account"))
    if not graph.ready() or not account:
        return {"connected": False, "missing": list(graph.missing()) + ([] if account else ["ads.meta_ad_account"])}
    out = {"connected": True, "platform": "Meta", "lines": [], "findings": [], "verdicts": [], "campaigns": []}
    th = meta.token_health(graph)
    if not th.get("ok"):
        return dict(out, problem="could not use the Meta token (%s)" % th.get("why", "")[:200])
    try:
        rows = meta.insights(graph, account, start.isoformat(), end.isoformat(), level="campaign")
        ad_rows = meta.insights(graph, account, start.isoformat(), end.isoformat(), level="ad")
    except meta.MetaError as exc:
        return dict(out, problem="could not read Meta (%s)" % str(exc)[:200])
    out["totals"] = meta.totals(rows)
    try:
        out["last30"] = out["totals"] if days >= 30 else meta.totals(meta.insights(
            graph, account, (end - timedelta(days=29)).isoformat(), end.isoformat(), level="campaign"))
    except meta.MetaError:
        out["last30"] = None
    out["campaigns"] = sorted(((r["campaign"], {"cost": r["spend"], "conversions": r["leads"], "cpl": r["cpl"]}) for r in rows),
                              key=lambda kv: -kv[1]["cost"])
    target = float((p.get("ads") or {}).get("target_cpl") or 0)
    cpls = [r["cpl"] for r in ad_rows if r.get("cpl")]
    best = min(cpls) if cpls else None
    for r in ad_rows:
        verdict, why = metaspec.judge({"spend": r["spend"], "leads": r["leads"], "hours_live": days * 24,
                                       "impressions": r["impressions"], "link_ctr": r["link_ctr"],
                                       "weekly_frequency": r["frequency"] * (7.0 / days) if days >= 7 else r["frequency"]},
                                      target, best)
        if verdict not in ("hold", "too_early"):
            out["verdicts"].append({"ad": r["ad"] or r["ad_id"], "verdict": verdict, "why": why})
    try:
        for a in meta.flagged(meta.ads_status(graph, account)):
            out["findings"].append("Meta %s ad %s" % (meta.FLAGGED.get(a["effective_status"], "flagged"), a["ad"] or a["ad_id"]))
    except meta.MetaError as exc:
        out["findings"].append("the Meta ads' review status could not be read (%s)" % str(exc)[:120])
    left = th.get("days_left")
    if left is not None and left <= 14:
        out["findings"].append("the Meta token expires in %d days" % max(0, int(left)))
    try:
        from ..autopilot import inbound_ads
        mic = inbound_ads.micro_setups(graph, account, p, end, datetime.now(timezone.utc))
        out["micro"] = [inbound_ads.micro_line(r, target) for r in mic.get("rows") or []]
        out["findings"] += list(mic.get("problems") or [])
    except Exception as exc:  # noqa: BLE001  (the micro setups are a read; the review still ships)
        out["findings"].append("the Meta ad sets could not be judged (%s)" % str(exc)[:120])
    return out


# ---------------------------------------------------------------------- from a posted report
def _n(v) -> float:
    t = str(v or "").replace("$", "").replace(",", "").replace("%", "").strip()
    if t in ("", "--", "-", " --"):
        return 0.0
    try:
        return float(t)
    except ValueError:
        return 0.0


def read_report(text: str) -> dict:
    """A Google Ads or Meta CSV export read into rows: {"kind": google_terms | google_campaigns | meta | "",
    "rows": [...]}. Title lines above the header (Google writes two) are skipped."""
    rows = list(csv.reader(io.StringIO(text or "")))
    for i, r in enumerate(rows):
        low = [c.strip().lower() for c in r]
        if "search term" in low:
            kind = "google_terms"
        elif any(c.startswith("amount spent") for c in low) and ("campaign name" in low or "ad name" in low or "ad set name" in low):
            kind = "meta"
        elif "campaign" in low and ("cost" in low or "conversions" in low):
            kind = "google_campaigns"
        else:
            continue
        out = []
        for row in rows[i + 1:]:
            d = {low[j]: (row[j] if j < len(row) else "") for j in range(len(low))}
            if not any(str(v).strip() for v in d.values()) or str(next(iter(d.values()), "")).lower().startswith("total"):
                continue
            if kind == "google_terms":
                out.append({"term": d.get("search term", ""), "campaign": d.get("campaign", ""), "cost": _n(d.get("cost")),
                            "clicks": _n(d.get("clicks")), "impressions": _n(d.get("impr.") or d.get("impressions")),
                            "conversions": _n(d.get("conversions"))})
            elif kind == "google_campaigns":
                out.append({"campaign": d.get("campaign", ""), "cost": _n(d.get("cost")), "clicks": _n(d.get("clicks")),
                            "conversions": _n(d.get("conversions"))})
            else:
                spent = next((_n(v) for k, v in d.items() if k.startswith("amount spent")), 0.0)
                indicator = (d.get("result indicator") or d.get("result type") or "").lower()
                leads = _n(d.get("results")) if ("lead" in indicator or not indicator) else 0.0
                out.append({"campaign": d.get("campaign name", ""), "adset": d.get("ad set name", ""), "ad": d.get("ad name", ""),
                            "spend": spent, "leads": leads, "frequency": _n(d.get("frequency")),
                            "impressions": _n(d.get("impressions")),
                            "link_ctr": _n(d.get("ctr (link click-through rate)") or d.get("link ctr"))})
        return {"kind": kind, "rows": [r for r in out if any(v for v in r.values())]}
    return {"kind": "", "rows": []}


def file_review(task: dict, p: dict) -> list[dict]:
    """Every CSV posted in the thread, read and judged the same way as an API pull."""
    try:
        from .. import attachments
        ws = Path(config.WORKSPACES_DIR) / str(task.get("agent") or "ads")
        rows = (FILES or attachments.fetch_for_turn)(task, ws)
    except Exception:  # noqa: BLE001  (Slack or the disk: no posted file to read)
        return []
    out = []
    target = float((p.get("ads") or {}).get("target_cpl") or 0)
    for r in rows or []:
        name = str(r.get("name") or "")
        if not r.get("path") or not name.lower().endswith(".csv"):
            continue
        try:
            text = (Path(config.WORKSPACES_DIR) / str(task.get("agent") or "ads") / r["path"]).read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        rep = read_report(text)
        if not rep["kind"]:
            out.append({"file": name, "kind": "", "lines": ["%s is not a Google Ads or Meta export this can read" % name]})
            continue
        part = {"file": name, "kind": rep["kind"], "lines": [], "negatives": [], "verdicts": []}
        if rep["kind"] == "google_terms":
            part["negatives"] = keywords.suggest_negatives(rep["rows"])
            spent = sum(x["cost"] for x in rep["rows"])
            part["lines"].append("%s: %d search terms, %s spent" % (name, len(rep["rows"]), _money(spent)))
        elif rep["kind"] == "google_campaigns":
            spent, conv = sum(x["cost"] for x in rep["rows"]), sum(x["conversions"] for x in rep["rows"])
            part["lines"].append("%s: %d campaigns, %s spent, %g conversions%s" % (
                name, len(rep["rows"]), _money(spent), conv, (", %s each" % _money(spent / conv)) if conv else ""))
        else:
            spent, leads = sum(x["spend"] for x in rep["rows"]), sum(x["leads"] for x in rep["rows"])
            part["lines"].append("%s: %d rows, %s spent, %g leads%s" % (
                name, len(rep["rows"]), _money(spent), leads, (", %s each" % _money(spent / leads)) if leads else ""))
            cpls = [x["spend"] / x["leads"] for x in rep["rows"] if x["leads"]]
            best = min(cpls) if cpls else None
            for x in rep["rows"]:
                v, why = metaspec.judge({"spend": x["spend"], "leads": x["leads"], "hours_live": 999,
                                         "impressions": x["impressions"], "link_ctr": x["link_ctr"] or None,
                                         "weekly_frequency": x["frequency"] or None}, target, best)
                if v not in ("hold", "too_early"):
                    part["verdicts"].append({"ad": x["ad"] or x["adset"] or x["campaign"], "verdict": v, "why": why})
        out.append(part)
    return out


# ---------------------------------------------------------------------- the review
VERDICT_WORDS = {"pause": "pause it", "rotate": "rotate it out", "fix_hook": "new opening", "refresh": "refresh it",
                 "raise": "room to raise its budget", "step_up": "room to step up its budget",
                 "step_back": "step its budget back a rung"}


def steps_and_coverage(g: dict, m: dict, p: dict, now: datetime | None = None) -> list[str]:
    """The Google bidding step, the Meta goal and the match key coverage, one line each (inbound.bidding,
    inbound.tracking, with the counts the watch stage uses)."""
    from inbound import bidding, tracking
    from ..autopilot import inbound_ads
    now = now or datetime.now(timezone.utc)
    out = []
    try:
        if g.get("connected") and g.get("last30") is not None:
            out.append(bidding.google_line(inbound_ads.google_counts(g["last30"], now)))
        if m.get("connected") and m.get("last30") is not None:
            out.append(bidding.meta_line(inbound_ads.meta_counts(m["last30"], now, p)))
        out.append(tracking.coverage_line(inbound_ads.coverage_30d(now)))
    except Exception as exc:  # noqa: BLE001  (a read that fails leaves the rest of the review)
        out.append("The bidding step and the match keys could not be read (%s)." % str(exc)[:120])
    return out


def run(task: dict) -> dict:
    inputs = store.payload_of(task).get("inputs") or {}
    folder = _folder(task)
    base = {"run_dir": str(folder)}
    p = _profile()
    days = days_of(inputs.get("days"))
    end = datetime.now(timezone.utc).astimezone(_tz()).date() - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    g = google_review(p, start, end) if (p.get("business") or {}).get("name") else {"connected": False, "missing": []}
    m = meta_review(p, start, end, days) if (p.get("business") or {}).get("name") else {"connected": False, "missing": []}
    posted = file_review(task, p)
    if not g.get("connected") and not m.get("connected") and not posted:
        miss = []
        if not (p.get("business") or {}).get("name"):
            miss.append("the inbound business profile")
        else:
            miss += ["Google Ads (%s)" % ", ".join(g.get("missing") or []), "Meta (%s)" % ", ".join(m.get("missing") or [])]
        return dict(base, ok=False, days=days, problem="there is nothing to read yet: connect %s, or post a Google Ads "
                    "search terms or campaign export, or a Meta Ads Manager export (CSV) in this thread" % " or ".join(miss))
    crm = crm_leads(start, end)
    steps = steps_and_coverage(g, m, p)
    micro = list(m.get("micro") or []) if m.get("connected") else []
    sections, negatives, verdicts, findings, problems = [], [], [], [], []
    for part, channel in ((g, "google_ads"), (m, "meta")):
        if not part.get("connected"):
            continue
        if part.get("problem"):
            problems.append(part["problem"])
            continue
        t = part.get("totals") or {}
        spent = float(t.get("cost", t.get("spend", 0)) or 0)
        got = float(t.get("conversions", t.get("leads", 0)) or 0)
        n_crm = crm.get(channel, 0)
        line = "%s: %s spent, %g %s by its own count%s; %d in the CRM%s" % (
            part["platform"], _money(spent), got, "conversions" if channel == "google_ads" else "leads",
            (" (%s each)" % _money(spent / got)) if got else "", n_crm, (" (%s each)" % _money(spent / n_crm)) if n_crm else "")
        sections.append(line)
        for camp, ct in (part.get("campaigns") or [])[:4]:
            c_spent, c_got = float(ct.get("cost") or 0), float(ct.get("conversions") or 0)
            sections.append("  %s: %s, %g%s" % (camp, _money(c_spent), c_got, (" at %s" % _money(c_spent / c_got)) if c_got else ""))
        negatives += part.get("negatives") or []
        verdicts += part.get("verdicts") or []
        findings += part.get("findings") or []
    for part in posted:
        sections += part.get("lines") or []
        negatives += part.get("negatives") or []
        verdicts += part.get("verdicts") or []
    negatives = sorted({(n["negative"], n["term"]): n for n in negatives}.values(), key=lambda n: -float(n.get("cost") or 0))
    files = folder / "files"
    md = ["# Ads review, %s to %s" % (start.isoformat(), end.isoformat()), ""] + ["- %s" % s.strip() for s in sections]
    if steps:
        md += ["", "## Bidding and tracking", ""] + ["- %s" % s for s in steps]
    if micro:
        md += ["", "## Meta micro setups (cost per qualified lead)", ""] + ["- %s" % s for s in micro]
    if findings:
        md += ["", "## To fix", ""] + ["- %s" % f for f in findings]
    if verdicts:
        md += ["", "## Ads by the kill and scale rules", ""] + ["- %s: %s (%s)" % (v["ad"], VERDICT_WORDS.get(v["verdict"], v["verdict"]), v["why"]) for v in verdicts]
    if negatives:
        md += ["", "## Search terms worth a negative", ""] + ["- %s: '%s' (%s)" % (n["negative"], n["term"], n["why"]) for n in negatives[:40]]
    if problems:
        md += ["", "## Could not read", ""] + ["- %s" % x for x in problems]
    (files / "ads_review.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    made = ["ads_review.md"]
    if negatives:
        with (files / "negatives.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["negative", "term", "cost", "why"], extrasaction="ignore", lineterminator="\n")
            w.writeheader()
            for n in negatives:
                w.writerow(n)
        made.append("negatives.csv")
    not_connected = [("Google Ads", g), ("Meta", m)]
    return dict(base, ok=True, days=days, start=start.isoformat(), end=end.isoformat(), sections=sections,
                steps=steps, micro=micro,
                findings=findings, verdicts=verdicts, negatives=negatives[:40], problems=problems, files=made,
                posted=[x["file"] for x in posted],
                not_connected=["%s (%s)" % (n, ", ".join(x.get("missing") or [])) for n, x in not_connected
                               if not x.get("connected") and x.get("missing")])


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        return "No ads review yet: %s." % (result.get("problem") or "no reason given")
    lines = ["Ads, %s to %s:" % (result["start"], result["end"])]
    lines += ["  %s" % s.strip() for s in (result.get("sections") or [])[:8]]
    lines += ["  %s" % s.strip() for s in (result.get("steps") or [])[:3]]
    for s in (result.get("micro") or [])[:4]:
        lines.append("  Micro setup %s" % s.strip())
    for f in (result.get("findings") or [])[:4]:
        lines.append("To fix: %s." % f)
    if result.get("verdicts"):
        lines.append("By the kill and scale rules: " + "; ".join("%s, %s" % (v["ad"], VERDICT_WORDS.get(v["verdict"], v["verdict"]))
                                                                  for v in result["verdicts"][:4]) + ".")
    if result.get("negatives"):
        n = result["negatives"]
        lines.append("%d search term(s) worth a negative, the costliest '%s' (%s): the weekly search term check stages "
                     "them for a person to release." % (len(n), n[0]["term"], n[0]["why"]))
    for x in (result.get("problems") or [])[:2]:
        lines.append(x[:1].upper() + x[1:] + ".")
    if result.get("not_connected"):
        lines.append("Not connected: %s." % "; ".join(result["not_connected"]))
    link = slack.file_url(task["id"], "ads_review.md")
    lines.append("File: ads_review.md%s" % ((": " + link) if link else ""))
    return "\n".join(lines)
