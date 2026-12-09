#!/usr/bin/env python3
"""Google search ads for seller leads: the keyword universe by intent and place, the negative list, responsive
search ads that pass the platform and seller copy rules, a paused Google Ads Editor import file, and the
search terms report mined for negatives.

    python google_ads.py doctor --example
    python google_ads.py keywords --example [--show 8] [--csv keywords.csv]
    python google_ads.py build --profile me.json --budget 2250 [--name "Sellers | Search"]
    python google_ads.py copy --example --group as_is
    python google_ads.py check --example --headline "Sell Your House As-Is" --headline "..." --description "..."
    python google_ads.py terms --profile me.json --csv search_terms.csv [--min-cost 10]
    python google_ads.py bank-check --profile me.json

Nothing here touches an ad account, spends money or calls an API. 'build' writes a CSV that Google Ads
Editor imports (Account, Import, From file) with the campaign, every ad group, keyword, negative and ad
PAUSED, so nothing runs until a person reviews it in Editor, posts it and turns it on.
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

from inbound import adsexport, compliance, copybank, keywords, textrules  # noqa: E402

AREA = "google_ads"
DAYS_IN_MONTH = 30.4


# ---------------------------------------------------------------------- plumbing every command shares
def die(msg: str, code: int = 2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def normal(p: dict) -> dict:
    p = dict(p or {})
    for k in ("business", "service_area", "keywords", "ads", "voice", "tracking_numbers"):
        if not isinstance(p.get(k), dict):
            p[k] = {}
    if not isinstance(p.get("competitors"), list):
        p["competitors"] = []
    p["business"].setdefault("service_area_business", True)
    return p


def load_profile(args) -> dict:
    """--example, else --profile, else the file INBOUND_PROFILE names. The profile must name the business."""
    if getattr(args, "example", False):
        path = EXAMPLE
    else:
        raw = getattr(args, "profile", None) or os.environ.get("INBOUND_PROFILE") or ""
        if not raw:
            die("no business profile: pass --profile your_profile.json (copy %s and fill it in), or --example "
                "to try the invented business" % EXAMPLE)
        path = Path(raw).expanduser()
    if not path.is_file():
        die("no profile file at %s" % path)
    try:
        p = normal(json.loads(path.read_text(encoding="utf-8")))
    except ValueError as exc:
        die("%s is not valid JSON: %s" % (path, exc))
    if not p["business"].get("name"):
        die("%s has no business.name" % path)
    if p["business"].get("example"):
        print("Note: this is the invented example business. Use your own profile before acting on anything.\n")
    return p


def out_dir(args) -> Path:
    if getattr(args, "out", None):
        d = Path(args.out).expanduser()
    else:
        d = Path(os.environ.get("INBOUND_OUT") or (Path.home() / "SiftStack" / "inbound")).expanduser() / AREA
    d.mkdir(parents=True, exist_ok=True)
    return d


def places_text(p: dict) -> str:
    area = p["service_area"]
    names = list(area.get("cities") or []) + ["%s County" % c.replace(" County", "") for c in area.get("counties") or []]
    return ", ".join(names) or "no service area set"


def google_findings(line: str) -> list:
    return compliance.check(line, "google_ad")


# ---------------------------------------------------------------------- commands
def cmd_doctor(args) -> int:
    p = load_profile(args)
    b, area, ads = p["business"], p["service_area"], p["ads"]
    checks = [
        ("service_area.cities or counties", bool(area.get("cities") or area.get("counties")),
         "keywords by place, campaign locations, the {City} in ads"),
        ("service_area.state", bool(area.get("state")), "the 'city tn' keyword forms and location names"),
        ("business.site", bool(b.get("site")), "the final URL every ad points to"),
        ("ads.google_monthly_budget or ads.monthly_budget", bool(ads.get("google_monthly_budget") or ads.get("monthly_budget")),
         "the build's daily budget (or pass --budget)"),
        ("ads.target_cpl", bool(ads.get("target_cpl")), "the search terms waste threshold you choose"),
        ("keywords.extra", bool((p.get("keywords") or {}).get("extra")), "optional: your own extra keywords"),
    ]
    print("Profile: %s (places: %s)" % (b.get("name"), places_text(p)))
    for name, ok, what in checks:
        print("  %-48s %-8s %s" % (name, "set" if ok else "missing", what))
    print("No keys needed: nothing here calls an API or an ad account.")
    return 0


def cmd_keywords(args) -> int:
    p = load_profile(args)
    groups = keywords.universe(p, include_situations=not args.no_situations)
    total = 0
    for group, words in groups.items():
        total += len(words)
        print("%s (%d)" % (group, len(words)))
        for w in words[:args.show]:
            print("    %s" % w)
    print("%d keywords in %d ad groups (exact and phrase match are added at build)." % (total, len(groups)))
    print("Campaign negatives (broad): %s" % ", ".join(keywords.NEGATIVES))
    print("Campaign negatives (phrase, so 'sell my house without a realtor' still matches): %s"
          % ", ".join(keywords.PHRASE_NEGATIVES))
    print("Never in ad text (registered marks and other companies' names): %s" % ", ".join(keywords.TRADEMARKS))
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["ad_group", "keyword", "exact", "phrase"])
            for group, words in groups.items():
                for kw in words:
                    w.writerow([group, kw, "[%s]" % kw, '"%s"' % kw])
        print("Wrote %s" % args.csv)
    return 0


def cmd_build(args) -> int:
    p = load_profile(args)
    ads = p["ads"]
    monthly = args.budget or float(ads.get("google_monthly_budget") or ads.get("monthly_budget") or 0)
    if monthly <= 0:
        die("pass --budget <dollars a month for Google search> (or set ads.google_monthly_budget in the profile)")
    kinds = tuple(k.strip() for k in args.match.split(",") if k.strip())
    bad = [k for k in kinds if k not in ("exact", "phrase", "broad")]
    if bad:
        die("--match takes exact, phrase or broad (got %s)" % ", ".join(bad))
    groups = keywords.universe(p, include_situations=not args.no_situations)
    # One campaign, or two when the sensitive avatar groups are present: the inherited, co-owned and date groups
    # go in a "| Situations" campaign that takes no audience lists (Google's sensitive categories).
    plans = adsexport.campaign_plans(p, args.name, round(monthly / DAYS_IN_MONTH, 2), copybank.google_ads(p, groups),
                                     groups=groups, final_url=args.final_url, match_kinds=kinds)
    out = out_dir(args)
    day = date.today().isoformat()
    csv_path = out / ("google_ads_editor_%s.csv" % day)
    csv_path.write_bytes(adsexport.editor_csv(plans).encode("utf-8"))
    (out / ("google_ads_plan_%s.json" % day)).write_bytes(json.dumps(plans, indent=1).encode("utf-8"))
    for plan in plans:
        for line in adsexport.summary(plan):
            print("  %s" % line)
    locs = plans[0]["locations"] if plans else []
    print("  Locations: %s" % "; ".join(locs) if locs else "  Locations: none (set the service area)")
    print("Editor file: %s" % csv_path)
    print("Import it in Google Ads Editor (Account, Import, From file). Everything arrives paused; review every row, "
          "post, then a person turns it on.")
    if "broad" in kinds:
        print("Note: broad match is on. Launch on exact and phrase, and add broad only once Smart Bidding has about "
              "30 qualified leads in 30 days.")
    problems = [x for plan in plans for x in plan["problems"]]
    for x in problems[:20]:
        print("  problem: %s" % x)
    return 1 if problems else 0


def cmd_copy(args) -> int:
    p = load_profile(args)
    place, county, state = copybank.place_of(p)
    ad = copybank.rsa_for(args.group, place or county, county, state)
    print("Ad group '%s' with %s filled in:" % (args.group, place or county or "no place"))
    for h in ad["headlines"]:
        flags = "; ".join(str(f) for f in google_findings(h))
        print("  H %-32s %2d%s" % (h, textrules.length(h), ("  " + flags) if flags else ""))
    for d in ad["descriptions"]:
        flags = "; ".join(str(f) for f in google_findings(d))
        print("  D %s (%d)%s" % (d, textrules.length(d), ("  " + flags) if flags else ""))
    print("  Paths: /%s/%s" % (ad["path1"], ad["path2"]))
    problems = adsexport.check_rsa(ad["headlines"], ad["descriptions"], ad["path1"], ad["path2"])
    for x in problems:
        print("  problem: %s" % x)
    return 1 if problems else 0


def cmd_check(args) -> int:
    if args.file:
        data = json.loads(Path(args.file).read_text(encoding="utf-8"))
        heads, descs = list(data.get("headlines") or []), list(data.get("descriptions") or [])
        p1, p2 = data.get("path1", ""), data.get("path2", "")
    else:
        heads, descs, p1, p2 = list(args.headline or []), list(args.description or []), args.path1, args.path2
    if not heads and not descs:
        die("pass --headline and --description (repeat each), or --file ad.json")
    problems = adsexport.check_rsa(heads, descs, p1, p2)
    blocks = 0
    for line in heads + descs:
        for f in google_findings(line):
            print("  %s ('%s')" % (f, line))
            blocks += 1 if f.severity == compliance.BLOCK else 0
    for x in problems:
        print("  problem: %s" % x)
    if not problems and not blocks:
        print("  clean: %d headlines and %d descriptions pass the RSA limits and the copy rules" % (len(heads), len(descs)))
    return 1 if (problems or blocks) else 0


def _money(v) -> float:
    try:
        return float(str(v or "0").replace("$", "").replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def cmd_terms(args) -> int:
    rows = list(csv.reader(Path(args.csv).read_text(encoding="utf-8-sig", errors="replace").splitlines()))
    head = next((i for i, r in enumerate(rows) if "search term" in [c.strip().lower() for c in r]), None)
    if head is None:
        die("%s has no 'Search term' column (export the Search terms report as CSV)" % args.csv)
    cols = [c.strip().lower() for c in rows[head]]
    terms = []
    for r in rows[head + 1:]:
        d = dict(zip(cols, r))
        t = str(d.get("search term") or "")
        if t and not t.lower().startswith("total"):
            terms.append({"term": t, "cost": _money(d.get("cost")), "clicks": _money(d.get("clicks")),
                          "conversions": _money(d.get("conversions"))})
    found = keywords.suggest_negatives(terms, args.min_cost)
    for s in found:
        print("  %-30s %-46s $%8.2f  %s" % (s["negative"][:30], s["term"][:46], s["cost"], s["why"]))
    print("%d of %d search terms worth a negative. Add them in Google Ads after a person reads the list; a term "
          "like 'what is my house worth' can be a seller, so ambiguous ones stay a person's call." % (len(found), len(terms)))
    return 0


def cmd_bank_check(args) -> int:
    p = load_profile(args)
    place, county, _ = copybank.place_of(p)
    probs = copybank.problems(places=tuple(x for x in (place or county, copybank.LONG_PLACE) if x))
    if not probs:
        print("The default ad copy is clean for %s and for a long place name: every line fits and passes the rules."
              % (place or county or "your area"))
        return 0
    for x in probs:
        print("  %s" % x)
    return 1


# ---------------------------------------------------------------------- argument parsing
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--profile", help="your business profile JSON (default: the file INBOUND_PROFILE names)")
    common.add_argument("--example", action="store_true", help="use the invented example business")
    common.add_argument("--out", help="folder for written files (default ~/SiftStack/inbound/google_ads)")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", parents=[common], help="what the profile allows")
    k = sub.add_parser("keywords", parents=[common], help="the keyword groups, negatives and marks to avoid")
    k.add_argument("--show", type=int, default=8, help="keywords to print per group")
    k.add_argument("--no-situations", action="store_true", help="leave out the situation ad groups")
    k.add_argument("--csv", help="write every keyword to this CSV")
    b = sub.add_parser("build", parents=[common], help="a paused Google Ads Editor import file")
    b.add_argument("--budget", type=float, default=0, help="dollars a month for Google search")
    b.add_argument("--name", default="Sellers | Search")
    b.add_argument("--final-url", default="", help="landing page (default business.site)")
    b.add_argument("--match", default="phrase,exact", help="match types (default phrase,exact)")
    b.add_argument("--no-situations", action="store_true", help="leave out the situation ad groups")
    c = sub.add_parser("copy", parents=[common], help="the default responsive search ad for one ad group")
    c.add_argument("--group", default="core", choices=sorted(copybank.GOOGLE_GROUPS))
    ch = sub.add_parser("check", parents=[common], help="check your own headlines and descriptions")
    ch.add_argument("--headline", action="append")
    ch.add_argument("--description", action="append")
    ch.add_argument("--path1", default="")
    ch.add_argument("--path2", default="")
    ch.add_argument("--file", help="JSON with headlines, descriptions, path1, path2")
    t = sub.add_parser("terms", parents=[common], help="a search terms export mined for negatives")
    t.add_argument("--csv", required=True)
    t.add_argument("--min-cost", type=float, default=0.0)
    sub.add_parser("bank-check", parents=[common], help="prove the default copy fits your place names")
    return ap


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    return {"doctor": cmd_doctor, "keywords": cmd_keywords, "build": cmd_build, "copy": cmd_copy,
            "check": cmd_check, "terms": cmd_terms, "bank-check": cmd_bank_check}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
