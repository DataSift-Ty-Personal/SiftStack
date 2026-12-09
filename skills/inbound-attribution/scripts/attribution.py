#!/usr/bin/env python3
"""Inbound lead attribution for a company that buys houses: one clean shape for every lead form payload (with the
consent it carried), the channel each lead came from and the evidence behind it, the cost per lead, appointment,
contract and deal by channel, and the most a lead can cost before a channel loses money.

    python attribution.py doctor --example
    python attribution.py lead --json payload.json [--source meta_lead_ad]
    python attribution.py rollup --leads leads.csv [--spend spend.csv] [--example]
    python attribution.py break-even --average-fee 12000 --leads-per-deal 20 [--spend-share 20]
    python attribution.py snippet --pixel-id 123456789 --google-tag AW-123456789
    python attribution.py bidding --conversions 22 --qualified 9 [--meta-leads 60 --instant-form] [--average-fee 15000]
    python attribution.py normal --metric google_cpl --value 210 [--market mid]
    python attribution.py normal --google 2250 --meta 750

It reads files you export (form payloads as JSON, leads and spend as CSV) and writes a report. It never contacts
a lead, never uploads a conversion and never touches an ad account. No key and no network are needed. A business
profile is optional here: it supplies your tracking numbers, average fee and target cost per contract.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
EXAMPLE = SKILL_DIR / "data" / "example_profile.json"
sys.path.insert(0, str(HERE))

from inbound import benchmarks, bidding, leadform, roi, tracking  # noqa: E402

AREA = "attribution"
DEFAULT_SPEND_SHARE = 20.0      # percent of the average fee you are willing to spend on ads per deal


# ---------------------------------------------------------------------- plumbing every command shares
def die(msg: str, code: int = 2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def load_profile(args) -> dict:
    """Optional here: --example, else --profile, else the file INBOUND_PROFILE names, else {}."""
    if getattr(args, "example", False):
        path = EXAMPLE
    else:
        raw = getattr(args, "profile", None) or os.environ.get("INBOUND_PROFILE") or ""
        if not raw:
            return {}
        path = Path(raw).expanduser()
    if not path.is_file():
        die("no profile file at %s" % path)
    try:
        p = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        die("%s is not valid JSON: %s" % (path, exc))
    if ((p or {}).get("business") or {}).get("example"):
        print("Note: this is the invented example business. Use your own profile before acting on anything.\n")
    return p if isinstance(p, dict) else {}


def out_dir(args) -> Path:
    if getattr(args, "out", None):
        d = Path(args.out).expanduser()
    else:
        d = Path(os.environ.get("INBOUND_OUT") or (Path.home() / "SiftStack" / "inbound")).expanduser() / AREA
    d.mkdir(parents=True, exist_ok=True)
    return d


def tracking_numbers(p: dict) -> dict:
    """Ten digits -> channel, from the profile's tracking_numbers."""
    return {"".join(ch for ch in str(k) if ch.isdigit())[-10:]: str(v)
            for k, v in ((p.get("tracking_numbers") or {}).items()) if v}


def read_csv(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def money(v) -> float:
    try:
        return float(str(v or "0").replace("$", "").replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def usd(v) -> str:
    return "-" if v is None else "$%s" % "{:,.0f}".format(v)


def break_even(fee: float, leads_per_deal: float, share_pct: float) -> tuple[float, float]:
    """(the cost per lead at which ad spend eats the whole fee, the cost per lead that keeps ad spend at share_pct
    of the fee)."""
    if fee <= 0 or leads_per_deal <= 0:
        return 0.0, 0.0
    be = fee / leads_per_deal
    return round(be, 2), round(be * share_pct / 100.0, 2)


# ---------------------------------------------------------------------- commands
def cmd_doctor(args) -> int:
    p = load_profile(args)
    ads = p.get("ads") or {}
    checks = [
        ("tracking_numbers", bool(p.get("tracking_numbers")), "calls to a tracking number credit its channel"),
        ("ads.average_fee", bool(ads.get("average_fee")), "break-even cost per lead (or pass --average-fee)"),
        ("ads.target_cost_per_contract", bool(ads.get("target_cost_per_contract")),
         "rollup advice per paid channel (or pass --target)"),
    ]
    print("Profile: %s" % (((p.get("business") or {}).get("name")) or "none (optional for this skill)"))
    for name, ok, what in checks:
        print("  %-30s %-8s %s" % (name, "set" if ok else "missing", what))
    print("No keys needed. Leads CSV columns it reads: stage, fee, channel (optional), utm_source, utm_medium, "
          "utm_campaign, gclid, gbraid, wbraid, fbclid, msclkid, landing_url, referrer, tracking_number, heard_about.")
    return 0


def cmd_lead(args) -> int:
    p = load_profile(args)
    data = json.loads(Path(args.json).read_text(encoding="utf-8"))
    payloads = data if isinstance(data, list) else [data]
    numbers = tracking_numbers(p)
    out = []
    for raw in payloads:
        if not isinstance(raw, dict):
            continue
        lead = leadform.normalize(raw, args.source)
        evidence = dict(lead.get("attribution") or {})
        evidence.update({k: v for k, v in lead.items() if k in ("source_form", "heard_about")})
        ch, why = roi.channel_of(evidence, numbers)
        ok, consent = leadform.can_text(lead)
        problems = leadform.problems(lead)
        name = " ".join(x for x in (lead.get("first_name"), lead.get("last_name")) if x) or "no name"
        house = ", ".join(x for x in (lead.get("street"), lead.get("city"), lead.get("state"), lead.get("zip")) if x)
        print("%s | %s | channel: %s (%s)" % (name, house or "no address", roi.CHANNELS.get(ch, ch), why))
        print("  may text or autodial: %s (%s)" % ("yes" if ok else "no", consent))
        print("  problems: %s" % ("; ".join(problems) or "none"))
        print("  dedupe key: %s" % leadform.key(lead))
        out.append({"lead": {k: v for k, v in lead.items() if k != "raw_keys"}, "channel": ch, "evidence": why,
                    "can_text": ok, "consent": consent, "problems": problems, "key": leadform.key(lead)})
    if args.save:
        path = out_dir(args) / ("leads_normalized_%s.json" % date.today().isoformat())
        path.write_text(json.dumps(out, indent=1), encoding="utf-8")
        print("Saved: %s" % path)
    return 0


def cmd_rollup(args) -> int:
    p = load_profile(args)
    ads = p.get("ads") or {}
    leads = read_csv(args.leads)
    if not leads:
        die("%s has no rows" % args.leads)
    spend: dict[str, float] = {}
    if args.spend:
        for r in read_csv(args.spend):
            ch = r.get("channel") or "other"
            spend[ch] = spend.get(ch, 0.0) + money(r.get("spend") or r.get("cost"))
    numbers = tracking_numbers(p)
    roll = roi.rollup(leads, spend, numbers)
    target = args.target or float(ads.get("target_cost_per_contract") or 0)
    fee = args.average_fee or float(ads.get("average_fee") or 0)
    rows = []
    print("%-30s %6s %6s %6s %6s %10s %8s %10s %10s" % ("channel", "leads", "appts", "contr", "closed", "spend", "CPL",
                                                        "per contr", "break-even"))
    for ch, r in sorted(roll["channels"].items(), key=lambda kv: (-kv[1]["leads"], kv[0])):
        per_deal = (r["revenue"] / r["closed"]) if (r["closed"] and r["revenue"]) else fee
        be = round(per_deal * r["closed"] / r["leads"], 2) if (r["leads"] and r["closed"] and per_deal) else None
        thin = r["leads"] < roi.MIN_LEADS and r["contract"] < roi.MIN_CONTRACTS
        rows.append({"channel": ch, "name": roi.CHANNELS.get(ch, ch), "leads": r["leads"], "appointments": r["appointment"],
                     "offers": r["offer"], "contracts": r["contract"], "closed": r["closed"], "spend": round(r["spend"], 2),
                     "revenue": round(r["revenue"], 2), "cpl": r["cpl"], "cost_per_appointment": r["cost_per_appointment"],
                     "cost_per_contract": r["cost_per_contract"], "cost_per_deal": r["cost_per_deal"],
                     "break_even_cpl": be, "thin_sample": thin})
        print("%-30s %6d %6d %6d %6d %10s %8s %10s %10s%s" % (
            roi.CHANNELS.get(ch, ch)[:30], r["leads"], r["appointment"], r["contract"], r["closed"], usd(r["spend"]),
            usd(r["cpl"]), usd(r["cost_per_contract"]), usd(be), "  (too few to judge)" if thin else ""))
    t = roll["total"]
    print("%-30s %6d %6d %6d %6d %10s %8s %10s" % ("all channels", t["leads"], t["appointment"], t["contract"],
                                                   t["closed"], usd(t["spend"]), usd(t["cpl"]), usd(t["cost_per_contract"])))
    print("Break-even: the cost per lead at which the channel's own lead-to-deal rate spends its whole fee "
          "(revenue per closed deal, else %s)." % ("the average fee %s" % usd(fee) if fee else "pass --average-fee"))
    for line in roi.recommend(roll, target or None):
        print("  %s" % line)
    if not target:
        print("  Set --target (or ads.target_cost_per_contract) for advice per paid channel.")
    path = out_dir(args) / ("channel_rollup_%s.csv" % date.today().isoformat())
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print("Saved: %s" % path)
    return 0


def cmd_break_even(args) -> int:
    p = load_profile(args)
    fee = args.average_fee or float((p.get("ads") or {}).get("average_fee") or 0)
    if fee <= 0:
        die("pass --average-fee (your average fee or gross profit per deal)")
    if args.leads_per_deal:
        lpd = args.leads_per_deal
    elif args.close_rate:
        lpd = 100.0 / args.close_rate
    else:
        die("pass --leads-per-deal or --close-rate (percent of leads that become a closed deal)")
    be, cap = break_even(fee, lpd, args.spend_share)
    print("At a %s average fee and %.1f leads per closed deal:" % (usd(fee), lpd))
    print("  break-even cost per lead: %s (ad spend would eat the whole fee)" % usd(be))
    print("  to keep ad spend at %.0f%% of the fee: %s a lead at most" % (args.spend_share, usd(cap)))
    print("  that is %s of ad spend per deal at break-even, %s at your share" % (usd(be * lpd), usd(cap * lpd)))
    print("Judge a channel by its cost per contract and per deal over months, never by cost per lead alone.")
    return 0


def cmd_snippet(args) -> int:
    """The capture script for every page with a lead form: it keeps the click ids, the utm tags, the seller avatar
    parameter, the landing page and the referrer for 90 days and fills the form's hidden fields at submit."""
    p = load_profile(args)
    ads = p.get("ads") or {}
    js = tracking.capture_snippet(pixel_id=args.pixel_id or str(ads.get("meta_pixel_id") or ""),
                                  google_tag_id=args.google_tag or str(ads.get("google_tag_id") or ""),
                                  cookie_days=args.days)
    path = out_dir(args) / "capture_snippet.html"
    path.write_bytes(js.encode("utf-8"))
    print("Saved: %s (paste it before </body> on every page with a form)" % path)
    print("Hidden fields every form needs (the script fills them): %s" % ", ".join(tracking.HIDDEN_FIELDS))
    print("The pixel fires PageView only; send the Lead from your server after the junk checks, so the ads learn "
          "from real sellers. With a Google tag the email and phone go to Google at submit (enhanced conversions).")
    return 0


def cmd_bidding(args) -> int:
    """Which Google bid strategy the last 30 days have earned, the Meta goal the volume supports, and what each
    stage is worth to send back as a conversion value."""
    p = load_profile(args)
    counts = {"conversions_30d": args.conversions, "qualified_30d": args.qualified, "value_30d": args.value_conversions,
              "cpa_30d": args.cpa}
    print(bidding.google_line(counts))
    print(bidding.meta_line({"leads_30d": args.meta_leads, "instant_form": args.instant_form}))
    fee = args.average_fee or float((p.get("ads") or {}).get("average_fee") or 0)
    if fee > 0:
        vals = bidding.stage_values(fee, (p.get("ads") or {}).get("stage_close_rates"))
        print("Conversion values at a %s fee (the fee times the share of sellers at that stage who close):" % usd(fee))
        for stage, v in vals.items():
            print("  %-12s %s" % (stage, usd(v)))
    print("Move a target 15 to 20% at most, and no more often than every 14 days.")
    return 0


def _count(v: float) -> str:
    """A planning count: whole above 10, one decimal below (1.9 contracts, 106 clicks)."""
    return "%d" % round(v) if v >= 10 else ("%.1f" % v).rstrip("0").rstrip(".")


def cmd_normal(args) -> int:
    """Where a number sits against what's normal for a market this size, or what a monthly budget normally buys."""
    p = load_profile(args)
    market = args.market or benchmarks.market_for(p)
    if args.metric:
        if args.value is None:
            die("pass --value with --metric")
        verdict, words = benchmarks.judge(args.metric, args.value, market)
        print("%s: %s" % (verdict, words))
        return 0
    if not (args.google or args.meta):
        die("pass --metric and --value, or --google and --meta (dollars a month) for what the budget normally buys; "
            "metrics: %s" % ", ".join(benchmarks.METRICS))
    exp = benchmarks.expected({"google_search": args.google, "meta": args.meta}, market)
    for chan in ("google_search", "meta", "total"):
        row = exp.get(chan) or {}
        if not row:
            continue
        print("%s:" % {"google_search": "Google search", "meta": "Meta", "total": "Total"}[chan])
        for k in ("clicks", "leads", "qualified", "appointments", "contracts"):
            lo, hi = row.get(k) or (None, None)
            if lo is None:
                continue
            print("  %-13s %s to %s a month" % (k, _count(lo), _count(hi)))
    print("Planning ranges: %s." % benchmarks.caveat())
    return 0


# ---------------------------------------------------------------------- argument parsing
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--profile", help="your business profile JSON (optional; default: the file INBOUND_PROFILE names)")
    common.add_argument("--example", action="store_true", help="use the invented example business")
    common.add_argument("--out", help="folder for reports (default ~/SiftStack/inbound/attribution)")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", parents=[common], help="what the profile supplies, and the CSV columns read")
    ld = sub.add_parser("lead", parents=[common], help="normalize form payloads and read their channel and consent")
    ld.add_argument("--json", required=True, help="one payload (an object) or several (a list)")
    ld.add_argument("--source", default="website",
                    help="website, meta_lead_ad, google_lead_form, call_tracking, zapier, or your own name")
    ld.add_argument("--save", action="store_true", help="write the normalized leads as JSON")
    r = sub.add_parser("rollup", parents=[common], help="cost per stage and break-even by channel")
    r.add_argument("--leads", required=True, help="CSV, one lead a row")
    r.add_argument("--spend", help="CSV: channel, spend")
    r.add_argument("--target", type=float, default=0, help="target cost per contract")
    r.add_argument("--average-fee", type=float, default=0, help="average fee per closed deal")
    b = sub.add_parser("break-even", parents=[common], help="the most a lead can cost")
    b.add_argument("--average-fee", type=float, default=0)
    b.add_argument("--leads-per-deal", type=float, default=0)
    b.add_argument("--close-rate", type=float, default=0, help="percent of leads that close")
    b.add_argument("--spend-share", type=float, default=DEFAULT_SPEND_SHARE,
                   help="percent of the fee you will spend on ads per deal (default 20)")
    sn = sub.add_parser("snippet", parents=[common], help="the capture script for every page with a lead form")
    sn.add_argument("--pixel-id", default="", help="your Meta pixel (dataset) id; default the profile's ads.meta_pixel_id")
    sn.add_argument("--google-tag", default="", help="your Google tag, AW-...; default the profile's ads.google_tag_id")
    sn.add_argument("--days", type=int, default=90, help="days a click is kept (default 90)")
    bd = sub.add_parser("bidding", parents=[common], help="the Google bid step earned, the Meta goal, stage values")
    bd.add_argument("--conversions", type=float, default=0, help="Google conversions in the last 30 days")
    bd.add_argument("--qualified", type=float, default=0, help="Qualified Lead conversions uploaded in the last 30 days")
    bd.add_argument("--value-conversions", type=float, default=0, help="value-bearing conversions near the deal, 30 days")
    bd.add_argument("--cpa", type=float, default=0, help="the 30-day cost per conversion")
    bd.add_argument("--meta-leads", type=float, default=0, help="Meta leads in the last 30 days")
    bd.add_argument("--instant-form", action="store_true", help="the Meta leads come from the instant form")
    bd.add_argument("--average-fee", type=float, default=0, help="your average fee, for the stage values")
    nm = sub.add_parser("normal", parents=[common], help="is a number normal, or what a budget normally buys")
    nm.add_argument("--metric", default="", help="for example google_cpl, meta_cpl, qualified_rate_google")
    nm.add_argument("--value", type=float, default=None)
    nm.add_argument("--google", type=float, default=0, help="dollars a month on Google search")
    nm.add_argument("--meta", type=float, default=0, help="dollars a month on Meta")
    nm.add_argument("--market", default="", help="small, mid or metro (default the profile's ads.market_size, else mid)")
    return ap


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    return {"doctor": cmd_doctor, "lead": cmd_lead, "rollup": cmd_rollup, "break-even": cmd_break_even,
            "snippet": cmd_snippet, "bidding": cmd_bidding, "normal": cmd_normal}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
