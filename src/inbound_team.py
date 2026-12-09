"""The inbound team from the command line: every job the Slack team runs, without Slack.

    python src/inbound_team.py doctor
    python src/inbound_team.py setup [--commit]
    python src/inbound_team.py grid --keyword "we buy houses" [--size 7 --spacing 1 --zoom 13] [--commit]
    python src/inbound_team.py audit [--site https://www.example.com] [--max-pages 60]
    python src/inbound_team.py schema [--out schema.json]
    python src/inbound_team.py speed --url https://www.example.com/
    python src/inbound_team.py gsc [--days 28]
    python src/inbound_team.py roi --leads leads.csv [--spend spend.csv] [--target 3000]
    python src/inbound_team.py lead --json payload.json [--source website]
    python src/inbound_team.py ppc --budget 1500 [--out editor.csv]
    python src/inbound_team.py keywords [--show 8]
    python src/inbound_team.py terms --csv search_terms.csv [--min-cost 10]
    python src/inbound_team.py meta --budget 1520 [--avatars inherited,landlord] [--base as_is] [--out meta_plan.md]

Anything that spends (the rank grid's searches) prints its cost and stops unless --commit is given.
Nothing here posts, sends or writes to an ad account; the brain's stages do that, after a person
releases the batch. The one CRM write is setup --commit, which makes the list, tags and fields the
intake writes to (never a record). The business profile: src/inbound/profile.py.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from inbound import (geo, googleapi, gsc, history, leadform, pagespeed, profile as prof, rankgrid,  # noqa: E402
                     roi, schema_ld, siteaudit)
from inbound.serp import SearchBudget, SerpApi  # noqa: E402


def _load_env() -> None:
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _profile(args) -> dict:
    p = prof.load(getattr(args, "profile", None), example_ok=getattr(args, "example", False))
    if not p.get("business", {}).get("name"):
        sys.exit("no business profile: copy team/inbound_profile.example.json to config/inbound_profile.json and "
                 "fill it in, or pass --example to try the invented business")
    return p


def cmd_doctor(args) -> int:
    p = prof.load(args.profile, example_ok=args.example)
    print("Profile: %s" % ((p.get("business") or {}).get("name") or "none set up"))
    for piece, blocks in prof.doctor(p):
        print("  missing %-38s blocks %s" % (piece, blocks))
    g = googleapi.Google()
    checks = [("SerpApi (rank grid, reviews watch, citations)", bool(os.environ.get("SERPAPI_KEY"))),
              ("Google sign-in for Business Profile, Search Console, Ads", g.ready()),
              ("Google Ads developer token", bool(os.environ.get("GOOGLE_ADS_DEVELOPER_TOKEN"))),
              ("Meta access token", bool(os.environ.get("META_ACCESS_TOKEN"))),
              ("PageSpeed key (optional)", bool(os.environ.get("PAGESPEED_API_KEY"))),
              ("Search Console property", bool(gsc.site_of(p)))]
    for name, ok in checks:
        print("  %-58s %s" % (name, "ready" if ok else "not set"))
    return 0


def cmd_setup(args) -> int:
    """The list Inbound, its tags and the lead fields on the account's own Open API key (src/inbound/account_setup.py)."""
    from inbound import account_setup
    if not (os.environ.get("REISIFT_API_KEY") or "").strip():
        return account_setup.run(None, args.commit)
    from agents.autopilot.crm import CRM
    return account_setup.run(CRM(), commit=args.commit)


def cmd_grid(args) -> int:
    p = _profile(args)
    pts = rankgrid.grid_points(p, args.size, args.spacing)
    zoom = args.zoom or geo.zoom_for_spacing(args.spacing)
    cost = len(pts) * float(os.environ.get("SERPAPI_USD") or 0.01)
    print("Rank grid '%s': %d points, %.1f miles apart, zoom %d, about $%.2f of SerpApi searches"
          % (args.keyword, len(pts), args.spacing, zoom, cost))
    if not args.commit:
        print("Dry: add --commit to run it.")
        return 0
    serp = SerpApi(cache_dir=history.files_dir("serp_cache"))
    result = rankgrid.scan(serp, args.keyword, pts, rankgrid.Target.from_profile(p), zoom=zoom,
                           progress=lambda i, n: print("  %d of %d" % (i, n), end="\r"))
    gid = history.save_grid(result)
    prev = history.last_grid(args.keyword, before_id=gid)
    png = rankgrid.heatmap_png(result, str(history.files_dir("grids") / ("grid_%d.png" % gid)))
    print()
    for line in rankgrid.summary_lines(result) + rankgrid.compare(prev, result):
        print(" ", line)
    print("Heatmap: %s (paid %d searches, %d from cache)" % (png, serp.paid, serp.cached))
    return 0


def cmd_audit(args) -> int:
    p = _profile(args)
    site = args.site or p["business"].get("site")
    if not site:
        sys.exit("no site: pass --site or set business.site in the profile")
    audit = siteaudit.crawl(site, max_pages=args.max_pages, profile=p)
    out = history.files_dir("audits") / "site_audit.json"
    out.write_text(json.dumps(audit, indent=1), encoding="utf-8")
    print("Crawled %d pages of %s" % (audit["crawled"], site))
    for line in siteaudit.summary(audit, top=12):
        print(" ", line)
    print("Full audit: %s" % out)
    return 0


def cmd_schema(args) -> int:
    p = _profile(args)
    node = schema_ld.business(p)
    text = schema_ld.script_tag(node)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print("Wrote %s" % args.out)
    else:
        print(text)
    return 0


def cmd_speed(args) -> int:
    d = pagespeed.run(args.url, args.strategy)
    print(json.dumps(d, indent=1))
    return 0 if not d.get("error") else 1


def cmd_gsc(args) -> int:
    p = _profile(args)
    site = gsc.site_of(p)
    g = googleapi.Google()
    if not (site and g.ready()):
        sys.exit("Search Console is not connected: set INBOUND_GSC_SITE (or business.gsc_site) and run "
                 "deploy/inbound_google_connect.py")
    start, end = gsc.window(args.days)
    rows = gsc.query(g, site, start, end, ("query",))
    print("Search Console %s to %s: %s" % (start, end, gsc.totals(rows)))
    print("Striking distance (positions 8 to 20):")
    for r in gsc.striking_distance(rows)[:15]:
        print("  %-55s pos %5.1f  %6d impressions" % (r["query"][:55], r["position"], r["impressions"]))
    print("Local searches:")
    for r in gsc.local_intent(rows, prof.places(p))[:15]:
        print("  %-55s pos %5.1f  %4d clicks" % (r["query"][:55], r["position"], r["clicks"]))
    return 0


def _rows(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def cmd_roi(args) -> int:
    p = prof.load(args.profile, example_ok=True)
    leads = _rows(args.leads)
    spend: dict[str, float] = {}
    if args.spend:
        for r in _rows(args.spend):
            spend[r.get("channel", "other")] = spend.get(r.get("channel", "other"), 0.0) + float(r.get("spend") or 0)
    numbers = {k[-10:]: v for k, v in (p.get("tracking_numbers") or {}).items()}
    roll = roi.rollup(leads, spend, numbers)
    for ch, r in sorted(roll["channels"].items(), key=lambda kv: -kv[1]["leads"]):
        print("%-28s leads %4d  appts %3d  contracts %3d  closed %3d  spend $%8.0f  CPL %s  per contract %s"
              % (roi.CHANNELS.get(ch, ch)[:28], r["leads"], r["appointment"], r["contract"], r["closed"], r["spend"],
                 r["cpl"], r["cost_per_contract"]))
    target = args.target or (p.get("ads") or {}).get("target_cost_per_contract")
    for line in roi.recommend(roll, float(target) if target else None):
        print(" ", line)
    return 0


def cmd_ppc(args) -> int:
    """A Google search campaign as a Google Ads Editor import file: every campaign, ad group, keyword,
    negative and ad paused, so nothing runs until a person reviews it in Editor and posts it."""
    from inbound import adsexport, copybank, keywords
    p = _profile(args)
    ads = p.get("ads") or {}
    monthly = args.budget or float(ads.get("google_monthly_budget") or ads.get("monthly_budget") or 0)
    if monthly <= 0:
        sys.exit("pass --budget <dollars a month for Google search>")
    groups = keywords.universe(p)
    # One campaign, or two when sensitive avatar groups are present: the inherited, co-owned and date groups
    # sit in a "| Situations" campaign that takes no audience lists (Google's sensitive categories).
    plans = adsexport.campaign_plans(p, args.name or "Sellers | Search", round(monthly / 30.4, 2),
                                     copybank.google_ads(p, groups), groups=groups)
    out = Path(args.out) if args.out else history.files_dir("ads") / "google_ads_editor.csv"
    out.write_bytes(adsexport.editor_csv(plans).encode("utf-8"))
    for plan in plans:
        for line in adsexport.summary(plan):
            print(" ", line)
    print("Editor file: %s (Google Ads Editor, Account, Import, From file; everything is paused)" % out)
    return 1 if any(plan["problems"] for plan in plans) else 0


def cmd_keywords(args) -> int:
    from inbound import keywords
    p = _profile(args)
    for group, words in keywords.universe(p).items():
        print("%s (%d)" % (group, len(words)))
        for w in words[:args.show]:
            print("   ", w)
    print("Negatives: %s" % ", ".join(keywords.NEGATIVES + keywords.PHRASE_NEGATIVES))
    print("Never in ad text: %s" % ", ".join(keywords.TRADEMARKS))
    return 0


def _money(v) -> float:
    try:
        return float(str(v or "0").replace("$", "").replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def cmd_terms(args) -> int:
    """A Google Ads search terms export (CSV) run through the seller negative list."""
    from inbound import keywords
    rows = list(csv.reader(Path(args.csv).read_text(encoding="utf-8-sig", errors="replace").splitlines()))
    head = next((i for i, r in enumerate(rows) if "search term" in [c.strip().lower() for c in r]), None)
    if head is None:
        sys.exit("%s has no Search term column (export the search terms report as CSV)" % args.csv)
    cols = [c.strip().lower() for c in rows[head]]
    terms = []
    for r in rows[head + 1:]:
        d = dict(zip(cols, r))
        if d.get("search term") and not str(d.get("search term")).lower().startswith("total"):
            terms.append({"term": d["search term"], "cost": _money(d.get("cost")), "clicks": _money(d.get("clicks")),
                          "conversions": _money(d.get("conversions"))})
    found = keywords.suggest_negatives(terms, args.min_cost)
    for s in found:
        print("  %-28s %-45s $%7.2f  %s" % (s["negative"][:28], s["term"][:45], s["cost"], s["why"]))
    print("%d of %d search terms worth a negative" % (len(found), len(terms)))
    return 0


def cmd_meta(args) -> int:
    """A Meta lead ad plan (Housing category, no personal-attribute targeting), written for a person to
    build in Ads Manager with everything paused."""
    from inbound import metaspec
    p = _profile(args)
    ads = p.get("ads") or {}
    monthly = args.budget or float(ads.get("meta_monthly_budget") or ads.get("monthly_budget") or 0)
    if monthly <= 0:
        sys.exit("pass --budget <dollars a month for Meta>")
    avatars = [a.strip() for a in (args.avatars or "").split(",") if a.strip()] or None
    spec = metaspec.campaign(p, monthly, avatars=avatars, base_angle=args.base or "as_is")
    out = Path(args.out) if args.out else history.files_dir("ads") / "meta_plan.md"
    out.write_bytes(metaspec.as_markdown(spec).encode("utf-8"))
    for line in metaspec.summary(spec):
        print(" ", line)
    print("Plan: %s (build it in Ads Manager with the Housing category declared, everything paused)" % out)
    return 1 if spec["problems"] else 0


def cmd_lead(args) -> int:
    payload = json.loads(Path(args.json).read_text(encoding="utf-8"))
    lead = leadform.normalize(payload, args.source)
    ch, why = roi.channel_of(lead.get("attribution") | lead)
    ok, consent = leadform.can_text(lead)
    print(json.dumps({k: v for k, v in lead.items() if k != "raw_keys"}, indent=1))
    print("channel: %s (%s)\ncan text: %s (%s)\nproblems: %s" % (ch, why, ok, consent, leadform.problems(lead) or "none"))
    return 0


def main(argv: list[str] | None = None) -> int:
    _load_env()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", help="a profile JSON file (default: INBOUND_PROFILE_JSON, then config/inbound_profile.json)")
    ap.add_argument("--example", action="store_true", help="use the invented example business")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    su = sub.add_parser("setup", help="make the list Inbound, its tags and the lead fields on your DataSift account")
    su.add_argument("--commit", action="store_true", help="make what is missing (default: say what would be made)")
    g = sub.add_parser("grid")
    g.add_argument("--keyword", required=True)
    g.add_argument("--size", type=int, default=7)
    g.add_argument("--spacing", type=float, default=1.0)
    g.add_argument("--zoom", type=int, default=0)
    g.add_argument("--commit", action="store_true")
    a = sub.add_parser("audit")
    a.add_argument("--site")
    a.add_argument("--max-pages", type=int, default=60)
    s = sub.add_parser("schema")
    s.add_argument("--out")
    sp = sub.add_parser("speed")
    sp.add_argument("--url", required=True)
    sp.add_argument("--strategy", default="mobile", choices=("mobile", "desktop"))
    gs = sub.add_parser("gsc")
    gs.add_argument("--days", type=int, default=28)
    r = sub.add_parser("roi")
    r.add_argument("--leads", required=True, help="CSV: one lead a row (channel or UTM columns, stage, fee)")
    r.add_argument("--spend", help="CSV: channel, spend")
    r.add_argument("--target", type=float, default=0)
    ld = sub.add_parser("lead")
    ld.add_argument("--json", required=True)
    ld.add_argument("--source", default="website")
    pp = sub.add_parser("ppc", help="a paused Google search campaign as a Google Ads Editor import file")
    pp.add_argument("--budget", type=float, default=0, help="dollars a month for Google search")
    pp.add_argument("--name", default="")
    pp.add_argument("--out")
    kw = sub.add_parser("keywords", help="the seller keyword groups, negatives and trademarks to avoid")
    kw.add_argument("--show", type=int, default=8, help="keywords to print per group")
    tm = sub.add_parser("terms", help="a search terms export run through the seller negative list")
    tm.add_argument("--csv", required=True)
    tm.add_argument("--min-cost", type=float, default=0.0)
    mt = sub.add_parser("meta", help="a Meta lead ad plan to build by hand in Ads Manager")
    mt.add_argument("--budget", type=float, default=0, help="dollars a month for Meta")
    mt.add_argument("--avatars", default="", help="seller avatars for the live micro setups, in order, comma separated")
    mt.add_argument("--base", default="as_is", help="the base angle every version is built on (default as_is)")
    mt.add_argument("--out")
    args = ap.parse_args(argv)
    return {"doctor": cmd_doctor, "setup": cmd_setup, "grid": cmd_grid, "audit": cmd_audit, "schema": cmd_schema, "speed": cmd_speed,
            "gsc": cmd_gsc, "roi": cmd_roi, "lead": cmd_lead, "ppc": cmd_ppc, "keywords": cmd_keywords,
            "terms": cmd_terms, "meta": cmd_meta}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
