#!/usr/bin/env python3
"""Meta (Facebook and Instagram) lead ads for seller leads, planned under the Housing special ad category as
micro setups: one ad set at $50 a day per seller avatar, one creative each, the avatar's callout as the first line
and in the first five seconds, filled in launch order with a control at three or more; the lead form with the
address first and the consent words; and the ladder a winner climbs ($50, $100, $150, $200, then 20% a day to a cap).

    python meta_ads.py doctor --example
    python meta_ads.py plan --profile me.json --budget 1520 [--avatars inherited,rental] [--base as_is]
    python meta_ads.py avatars --example
    python meta_ads.py angles --example
    python meta_ads.py check --example --text "We buy houses in Knox County as they are."
    python meta_ads.py budget --monthly 4560
    python meta_ads.py form --example
    python meta_ads.py judge --profile me.json --csv adsets.csv [--target-cpl 60]

Nothing here touches an ad account, spends money or calls an API. 'plan' writes a page a person builds from in
Ads Manager, with the campaign declared in the Housing category and everything paused until a person turns it on.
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

from inbound import avatars, compliance, copybank, metaspec, textrules  # noqa: E402

AREA = "meta_ads"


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


def monthly_budget(args, p: dict) -> float:
    ads = p["ads"]
    m = args.budget or float(ads.get("meta_monthly_budget") or ads.get("monthly_budget") or 0)
    if m <= 0:
        die("pass --budget <dollars a month for Meta> (or set ads.meta_monthly_budget in the profile)")
    return m


# ---------------------------------------------------------------------- commands
def cmd_doctor(args) -> int:
    p = load_profile(args)
    b, area, ads = p["business"], p["service_area"], p["ads"]
    c = area.get("center") or {}
    checks = [
        ("service_area.counties or cities", bool(area.get("counties") or area.get("cities")),
         "how the ads name the place ({Area}) and the locations note"),
        ("service_area.center or business lat/lng", bool(c.get("lat") or (b.get("lat") and b.get("lng"))),
         "the location pin (radius 15 miles at least)"),
        ("service_area.radius_miles", bool(area.get("radius_miles")), "the pin radius (never under 15 miles)"),
        ("business.site", bool(b.get("site")), "where the ads send people and the form's privacy link"),
        ("ads.meta_ad_account", bool(ads.get("meta_ad_account")), "the ad account the campaign is built in"),
        ("ads.meta_page_id", bool(ads.get("meta_page_id")), "the Facebook page the ads run from"),
        ("ads.meta_pixel_id", bool(ads.get("meta_pixel_id")), "the pixel your own page fires Lead on"),
        ("ads.meta_monthly_budget or ads.monthly_budget", bool(ads.get("meta_monthly_budget") or ads.get("monthly_budget")),
         "the budget split (or pass --budget)"),
        ("ads.target_cpl", bool(ads.get("target_cpl")), "judge: the ladder's step up, step back and pause rules"),
    ]
    print("Profile: %s" % b.get("name"))
    for name, ok, what in checks:
        print("  %-46s %-8s %s" % (name, "set" if ok else "missing", what))
    print("No keys needed: nothing here calls Meta or an ad account.")
    return 0


def avatar_ids(text: str) -> list[str]:
    """Avatar ids from what someone typed: "inherited, rental", "needs work, moving". An unknown word stops."""
    out = []
    for piece in [x.strip() for x in (text or "").replace(" and ", ",").split(",") if x.strip()]:
        aid = piece.lower() if piece.lower() in avatars.AVATARS else avatars.match_angle(piece)
        if not aid:
            die("not an avatar: %r; the seven are %s" % (piece, ", ".join(avatars.names()[a] for a in avatars.ORDER)))
        if aid not in out:
            out.append(aid)
    return out


def cmd_plan(args) -> int:
    p = load_profile(args)
    if args.base not in copybank.META_ANGLES:
        die("unknown base angle %r; choose from %s" % (args.base, ", ".join(copybank.META_ORDER)))
    spec = metaspec.campaign(p, monthly_budget(args, p), destination=args.destination,
                             avatars=avatar_ids(args.avatars) or None, base_angle=args.base,
                             max_ad_sets=args.max_ad_sets, name=args.name)
    out = out_dir(args)
    day = date.today().isoformat()
    md = out / ("meta_plan_%s.md" % day)
    md.write_bytes(metaspec.as_markdown(spec).encode("utf-8"))
    (out / ("meta_plan_%s.json" % day)).write_bytes(json.dumps(spec, indent=1).encode("utf-8"))
    for line in metaspec.summary(spec):
        print("  %s" % line)
    for m in spec.get("missing") or []:
        print("  missing: %s" % m)
    print("Plan: %s" % md)
    print("Build it in Ads Manager: declare the Housing special ad category on the campaign, keep everything paused, "
          "preview on a phone with the sound off, and let a person turn it on. Meta's housing rules change: confirm "
          "them in Ads Manager before launch (read %s)." % metaspec.VERIFIED)
    for x in spec.get("problems") or []:
        print("  problem: %s" % x)
    return 1 if spec.get("problems") else 0


def cmd_avatars(args) -> int:
    p = load_profile(args)
    area = copybank.area_of(p) or "your area"
    for aid in avatars.ORDER:
        c = avatars.meta_copy(aid, area)
        print("%s (%s)" % (avatars.name_of(aid), aid))
        print("  Callout%s: %s" % (" (a person reads it first)" if c.get("review") else "", c.get("hook", "")))
        print("  The one visual to film: %s" % c.get("visual", ""))
        for h in c.get("headlines") or []:
            print("  Headline (%d): %s" % (textrules.length(h), h))
    print("Each avatar is a micro setup: one ad set at $50 a day whose first line and first five seconds name it. "
          "A version changes the callout and one visual, nothing else, and is built on the winning ad.")
    return 0


def cmd_angles(args) -> int:
    p = load_profile(args)
    area = copybank.area_of(p) or "your area"
    for a in copybank.meta_angles(p):
        print("%s: %s" % (a["name"], a["says"]))
        for t in a["primary"]:
            print("  Primary: %s" % t)
            for f in copybank.meta_findings(t):
                print("    %s" % f)
        for h in a["headlines"]:
            print("  Headline (%d): %s" % (textrules.length(h), h))
            for f in copybank.meta_findings(h, "headline"):
                print("    %s" % f)
        print("  Description: %s. Button: %s." % (a["description"], a["cta"]))
    print("The place is written as '%s'. These are the base angles every avatar version is built on; none names "
          "a situation or says the reader is in one." % area)
    return 0


def cmd_check(args) -> int:
    text = Path(args.file).read_text(encoding="utf-8") if args.file else (args.text or "")
    if not text.strip():
        die("pass --text or --file")
    kind = "headline" if args.headline else "primary"
    findings = copybank.meta_findings(text, kind)
    print("Meta %s check (Housing category):" % kind)
    if not findings:
        print("  clean: no rule broken")
    for f in findings:
        print("  %s" % f)
    if kind == "primary":
        hook = copybank.hook(text)
        print("  Hook shown before 'See more' (%d characters, keep it under 125): %s" % (len(hook), hook))
    return 1 if compliance.blocking(findings) else 0


def cmd_budget(args) -> int:
    split = metaspec.budget_split(args.monthly, args.avatars, args.daily, args.max_ad_sets)
    print(split["note"])
    print("Live micro setups: %d at $%.2f a day each; %d avatar(s) on the bench to rotate in when one is paused."
          % (split["ad_sets"], split["per_ad_set_daily"], split["bench"]))
    print("Ladder for a winner: %s; one change per ad set per day." % metaspec.ladder_words())
    return 0


def cmd_form(args) -> int:
    p = load_profile(args)
    form = metaspec.lead_form(p)
    print("%s (%s)" % (form["name"], form["form_type"]))
    print("Intro: %s. %s" % (form["intro"]["headline"], form["intro"]["body"]))
    for q in form["questions"]:
        print("  %s%s" % (q.get("label") or q["type"], (": " + ", ".join(q["options"])) if q.get("options") else ""))
    print("Consent, beside the phone field (optional checkbox; have counsel review it):")
    print("  %s" % form["consent"]["text"])
    print("Privacy policy link: %s" % (form["privacy_policy_url"] or "set business.site (the form needs one)"))
    print("Thank you: %s. %s" % (form["thank_you"]["headline"], form["thank_you"]["body"]))
    print("Never ask about the mortgage, payments, income, age or marital status on the form.")
    return 0


def _num(v):
    s = str(v or "").replace("$", "").replace(",", "").replace("%", "").strip()
    try:
        return float(s) if s else None
    except ValueError:
        return None


def cmd_judge(args) -> int:
    p = load_profile(args)
    target = args.target_cpl or float(p["ads"].get("target_cpl") or 0)
    if target <= 0:
        die("pass --target-cpl (your target cost per qualified lead) or set ads.target_cpl in the profile")
    with open(args.csv, newline="", encoding="utf-8-sig") as f:
        rows = [{(k or "").strip().lower(): v for k, v in r.items()} for r in csv.DictReader(f)]
    keys = ("spend", "leads", "hours_live", "days_live", "impressions", "link_ctr", "weekly_frequency", "leads_3d",
            "spend_3d", "leads_7d", "spend_7d", "daily_budget")
    stats = []
    for r in rows:
        s = {k: _num(r.get(k)) for k in keys}
        stats.append((r.get("name") or r.get("ad_set") or "ad set", {k: v for k, v in s.items() if v is not None}))
    cpls = [s["spend"] / s["leads"] for _, s in stats if s.get("leads") and s.get("spend")]
    best = min(cpls) if cpls else None
    print("Judged against a $%.0f target cost per qualified lead%s:" % (target, (", best ad set $%.0f a lead" % best) if best else ""))
    for name, s in stats:
        j = metaspec.judge_budget(s, target, best)      # the reason already says the rung it moves to
        print("  %-34s %-10s %s" % (str(name)[:34], j["verdict"], j["why"]))
    print("One change per ad set per day; step back a rung before pausing; judge on qualified leads from your CRM, "
          "not Meta's lead count.")
    return 0


# ---------------------------------------------------------------------- argument parsing
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--profile", help="your business profile JSON (default: the file INBOUND_PROFILE names)")
    common.add_argument("--example", action="store_true", help="use the invented example business")
    common.add_argument("--out", help="folder for written files (default ~/SiftStack/inbound/meta_ads)")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", parents=[common], help="what the profile allows")
    pl = sub.add_parser("plan", parents=[common], help="the whole campaign as a page to build from")
    pl.add_argument("--budget", type=float, default=0, help="dollars a month for Meta")
    pl.add_argument("--destination", choices=("website", "instant_form"), default="",
                    help="your own page or Meta's instant form (default: your page when business.site is set)")
    pl.add_argument("--avatars", default="", help="seller avatars for the live setups, in order (default: the launch order)")
    pl.add_argument("--base", default="as_is", help="the base angle every version is built on: %s" % ", ".join(copybank.META_ORDER))
    pl.add_argument("--max-ad-sets", type=int, default=8)
    pl.add_argument("--name", default="")
    sub.add_parser("avatars", parents=[common], help="the seven seller avatars: each callout and the one visual to film")
    sub.add_parser("angles", parents=[common], help="the base angles filled in for your area")
    c = sub.add_parser("check", parents=[common], help="check your own primary text or headline")
    c.add_argument("--text", default="")
    c.add_argument("--file")
    c.add_argument("--headline", action="store_true", help="check it as a headline (40 characters)")
    b = sub.add_parser("budget", parents=[common], help="how a monthly budget becomes micro setups")
    b.add_argument("--monthly", type=float, required=True)
    b.add_argument("--avatars", type=int, default=len(avatars.ORDER), help="avatars to fill (default 8)")
    b.add_argument("--daily", type=float, default=metaspec.MICRO_DAILY, help="dollars a day for one micro setup (50)")
    b.add_argument("--max-ad-sets", type=int, default=8)
    sub.add_parser("form", parents=[common], help="the instant form: address first, consent beside the phone")
    j = sub.add_parser("judge", parents=[common],
                       help="pause, step back, rotate, fix the opening, refresh, step up or hold each ad set")
    j.add_argument("--csv", required=True,
                   help="one ad set a row: name, spend, leads (qualified), hours_live, days_live, impressions, link_ctr, "
                        "weekly_frequency, spend_3d, leads_3d, spend_7d, leads_7d, daily_budget")
    j.add_argument("--target-cpl", type=float, default=0)
    return ap


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    return {"doctor": cmd_doctor, "plan": cmd_plan, "avatars": cmd_avatars, "angles": cmd_angles, "check": cmd_check,
            "budget": cmd_budget, "form": cmd_form, "judge": cmd_judge}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
