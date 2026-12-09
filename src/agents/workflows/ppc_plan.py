"""ppc_plan: a Google Ads search campaign for the service area, as a Google Ads Editor file with everything
paused (Penn's workflow, team/roster.yaml).

A monthly budget in; out come the keyword groups by seller intent with phrase and exact match, the seller
negative list (buyers, renters, job seekers, students of wholesaling), a responsive search ad per group from
the copy bank (inbound/copybank.py) with every line checked against Google's ad rules and the seller copy
rules, the budget and bidding, and one CSV Google Ads Editor imports (Account, Import, From file), plus a
readable plan.

Seller avatars (inbound/avatars.py): one ad group per avatar, its final URL carrying ?a=<avatar> so the page
says what the ad said, its exact seeds in exact match only. The inherited, co-owned and date groups go in a
second campaign, Situations, which takes no audience lists: Google treats searches about a death, a divorce or
debt as sensitive, so that campaign uses no Customer Match, no data segments and no audience expansion.

Why a file and not the API: a campaign is the most expensive thing the team can make by mistake. Editor shows
every row before it posts and imports everything paused. Nothing here touches the ad account; a person
imports the file, reviews it, posts it paused and turns it on.

Free: no vendor, no model. It runs the same in plan mode and live.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from .. import config, slack, store

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import adsexport, avatars, compliance, copybank, history, keywords  # noqa: E402
from inbound import profile as profile_mod  # noqa: E402

NAME = "ppc_plan"
PROFILE = None              # the selftest puts the invented example here
DAYS_IN_MONTH = 30.4
HOUSING_POLICY = ("Google's housing ad rules in the US: no targeting by age, gender, parental or marital status, "
                  "or ZIP code. Cities and counties are fine.")
CHECKLIST = [
    "Conversion tracking first: a test lead from the landing page shows in Google Ads (Goals, Conversions) and in the "
    "CRM before a dollar is spent.",
    "Add a call asset with the tracking number, so a call from the ad is counted (a phone number in ad text is refused).",
    "Locations: people in or regularly in the area (presence), not people searching about it.",
    "Bidding: the file starts on Maximize clicks; set a bid limit in Editor before posting. Move to Maximize "
    "conversions once the campaign has about 15 recorded conversions in 30 days: a conversion bid strategy with "
    "no conversions bids blind.",
    "Google's auto-applied recommendations off, the Display Network off, no Performance Max to start.",
    "Import the file, review every row, post it: everything stays paused until a person turns it on.",
]


def _profile() -> dict:
    return PROFILE if PROFILE is not None else profile_mod.load()


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def budget_of(text, profile: dict | None = None) -> float:
    """Dollars a month from what someone typed ('1500', '$1,500', '1.5k'), else the profile's monthly budget."""
    t = str(text or "").strip().lower().replace(",", "").replace("$", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(k)?", t)
    if m:
        v = float(m.group(1)) * (1000 if m.group(2) else 1)
        if v > 0:
            return round(v, 2)
    ads = (profile or {}).get("ads") or {}
    for key in ("google_monthly_budget", "monthly_budget"):
        try:
            v = float(ads.get(key) or 0)
        except (TypeError, ValueError):
            v = 0.0
        if v > 0:
            return v
    return 0.0


def place_label(profile: dict) -> str:
    area = (profile or {}).get("service_area") or {}
    counties = [c.replace(" County", "") for c in area.get("counties") or [] if c]
    if counties:
        return " and ".join(counties[:2]) + (" and more" if len(counties) > 2 else "")
    cities = [c for c in area.get("cities") or [] if c]
    return cities[0] if cities else "Service Area"


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:50] or "plan"


def warnings_of(plan: dict) -> list[str]:
    """Lines that pass but want a person's eye (a situation named in neutral words, a superlative)."""
    out = []
    for g in plan.get("ad_groups") or []:
        for line in list(g.get("headlines") or []) + list(g.get("descriptions") or []):
            for f in compliance.check(line, "google_ad"):
                if f.severity == compliance.WARN:
                    out.append("%s: '%s' (%s)" % (g["name"], line, f.message))
    return list(dict.fromkeys(out))


def combined(plans: list[dict], daily: float) -> dict:
    """The campaigns as one plan a reader can walk: every ad group (each knowing its campaign), the problems of
    all, and the campaigns themselves under "campaigns"."""
    first = plans[0]
    return {"campaign": first["campaign"], "campaigns": plans, "daily_budget": round(float(daily), 2),
            "bid_strategy": first["bid_strategy"], "locations": first["locations"], "negatives": first["negatives"],
            "phrase_negatives": first["phrase_negatives"],
            "ad_groups": [dict(g, campaign=p["campaign"], audience_lists=p.get("audience_lists", True))
                          for p in plans for g in p["ad_groups"]],
            "problems": [x for p in plans for x in p["problems"]]}


def avatar_groups(plan: dict) -> list[dict]:
    """The seller avatars' ad groups: avatar, its name, the group, the final URL, and whether the group's campaign
    takes audience lists."""
    out = []
    for g in plan.get("ad_groups") or []:
        if g.get("avatar") and g["avatar"] != avatars.GENERAL:
            out.append({"avatar": g["avatar"], "name": avatars.name_of(g["avatar"]), "group": g["name"],
                        "final_url": g.get("final_url", ""), "campaign": g.get("campaign", ""),
                        "audience_lists": g.get("audience_lists", True), "sensitive": g.get("sensitive", "")})
    return out


def summary_md(plan: dict, monthly: float, warnings: list[str], csv_name: str) -> str:
    n_kw = sum(len(g["keywords"]) for g in plan["ad_groups"])
    camps = plan.get("campaigns") or [plan]
    out = ["# %s" % plan["campaign"], "",
           "Google search only, %d campaign%s, %d ad groups, %d keywords (phrase and exact), %d negatives, $%.2f a day "
           "($%s a month), %s, everything paused." % (
               len(camps), "" if len(camps) == 1 else "s", len(plan["ad_groups"]), n_kw,
               len(plan["negatives"]) + len(plan["phrase_negatives"]), plan["daily_budget"], "{:,.0f}".format(monthly),
               plan["bid_strategy"]),
           "", "Import: Google Ads Editor, Account, Import, From file, then pick `%s`." % csv_name, ""]
    if len(camps) > 1:
        out += ["## Campaigns", ""] + ["- %s: $%.2f a day, %d ad groups%s" % (
            c["campaign"], c["daily_budget"], len(c["ad_groups"]),
            (", %s" % c["audience_note"]) if c.get("audience_note") else ", audience lists allowed") for c in camps] + [""]
    av = avatar_groups(plan)
    if av:
        out += ["## Seller avatars", "", "Each avatar's ad group sends people to the page with its own parameter, so the "
                "page says what the ad said.", ""]
        out += ["- %s (%s): %s%s" % (a["name"], a["group"], a["final_url"] or "the site, with ?%s" % avatars.url_param(a["avatar"]),
                                     "" if a["audience_lists"] else "; no audience lists") for a in av] + [""]
    out += ["## Locations", ""] + ["- %s" % loc for loc in plan["locations"]] + ["", HOUSING_POLICY, "", "## Ad groups", ""]
    for g in plan["ad_groups"]:
        sample = ", ".join(t for _, t in g["keywords"][:4])
        out += ["### %s" % g["name"], "", "%d keywords, for example %s" % (len(g["keywords"]), sample),
                "Campaign: %s. Final URL: %s" % (g.get("campaign", plan["campaign"]), g.get("final_url") or "not set"), "",
                "Headlines (%d):" % len(g["headlines"])]
        out += ["- %s (%d)" % (h, len(h)) for h in g["headlines"]]
        out += ["", "Descriptions:"] + ["- %s (%d)" % (d, len(d)) for d in g["descriptions"]]
        out += ["", "Display path: /%s/%s" % (g["path1"], g["path2"]), ""]
    out += ["## Negatives", "", "Broad: " + ", ".join(plan["negatives"]), "", "Phrase: " + ", ".join(plan["phrase_negatives"]), "",
            "Never written in an ad: " + ", ".join(keywords.TRADEMARKS) + " (trademarks).", ""]
    if warnings:
        out += ["## Lines a person should read", ""] + ["- %s" % w for w in warnings] + [""]
    if plan["problems"]:
        out += ["## Problems to fix before importing", ""] + ["- %s" % p for p in plan["problems"]] + [""]
    out += ["## Before anything spends", ""] + ["- %s" % c for c in CHECKLIST] + [""]
    return "\n".join(out)


def run(task: dict) -> dict:
    inputs = store.payload_of(task).get("inputs") or {}
    folder = _folder(task)
    base = {"run_dir": str(folder)}
    p = _profile()
    if not (p.get("business") or {}).get("name"):
        return dict(base, ok=False, problem="no inbound business profile is set up yet",
                    missing=[m for m, _ in profile_mod.doctor(p)][:4])
    monthly = budget_of(inputs.get("monthly_budget"), p)
    if monthly <= 0:
        return dict(base, ok=False, problem="a plan needs a monthly budget for Google search (for example 1500)")
    daily = round(monthly / DAYS_IN_MONTH, 2)
    groups = keywords.universe(p)
    ads = copybank.google_ads(p, groups)
    name = "Sellers | %s | Search" % place_label(p)
    plans = adsexport.campaign_plans(p, name, daily, ads, groups=groups)
    plan = combined(plans, daily)
    warn = warnings_of(plan)
    files = folder / "files"
    stem = _slug(place_label(p))
    csv_name = "%s_google_ads_editor.csv" % stem
    md_name = "%s_search_plan.md" % stem
    (files / csv_name).write_text(adsexport.editor_csv(plans), encoding="utf-8")
    (files / md_name).write_text(summary_md(plan, monthly, warn, csv_name), encoding="utf-8")
    (files / "plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
    n_kw = sum(len(g["keywords"]) for g in plan["ad_groups"])
    av = avatar_groups(plan)
    history.add_draft("ppc_plan", name, {"monthly": monthly, "daily": daily, "ad_groups": len(plan["ad_groups"]),
                                         "keywords": n_kw, "campaigns": [c["campaign"] for c in plans],
                                         "task": int(task["id"]), "file": csv_name})
    missing = [m for m, _ in profile_mod.doctor(p) if m in ("business.site", "ads.google_customer_id", "a real profile")]
    return dict(base, ok=True, campaign=name, monthly=monthly, daily=daily, ad_groups=len(plan["ad_groups"]),
                keywords=n_kw, negatives=len(plan["negatives"]) + len(plan["phrase_negatives"]),
                campaigns=[{"name": c["campaign"], "daily": c["daily_budget"], "ad_groups": len(c["ad_groups"]),
                            "audience_lists": c.get("audience_lists", True), "audience_note": c.get("audience_note", "")}
                           for c in plans],
                avatar_groups=av, no_audience=[a["name"] for a in av if not a["audience_lists"]],
                problems=plan["problems"], warnings=warn, files=[csv_name, md_name, "plan.json"],
                summary=[line for c in plans for line in adsexport.summary(c)], missing=missing,
                example=profile_mod.is_example(p))


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        miss = result.get("missing") or []
        return "No Google Ads plan yet: %s.%s" % (result.get("problem") or "no reason given",
                                                  (" Set up first: %s." % ", ".join(miss)) if miss else "")
    lines = ["%s: %d ad groups, %s keywords, %d negatives, $%.2f a day ($%s a month), all paused." % (
        result["campaign"], result["ad_groups"], "{:,}".format(result["keywords"]), result["negatives"], result["daily"],
        "{:,.0f}".format(result["monthly"]))]
    camps = result.get("campaigns") or []
    if len(camps) > 1:
        lines.append("Two campaigns: " + "; ".join("%s at $%.2f a day (%d ad groups)" % (c["name"], c["daily"], c["ad_groups"])
                                                   for c in camps) + ".")
    av = result.get("avatar_groups") or []
    if av:
        lines.append("Seller avatar ad groups, each sending people to the page with its own parameter: %s." % "; ".join(
            "%s (%s, ?%s)" % (a["name"], a["group"], avatars.url_param(a["avatar"])) for a in av))
    if result.get("no_audience"):
        lines.append("No audience lists on %s: Google treats searches about a death, a divorce or debt as sensitive, so "
                     "their campaign uses no Customer Match, no data segments and no audience expansion." % ", ".join(
                         result["no_audience"]))
    if result.get("problems"):
        lines.append("%d problem(s) to fix before importing, first: %s" % (len(result["problems"]), result["problems"][0]))
    else:
        lines.append("Every ad line passed Google's limits and the seller copy rules.")
    if result.get("warnings"):
        lines.append("%d line(s) name a situation in neutral words and want a person's eye, for example %s" % (
            len(result["warnings"]), result["warnings"][0]))
    if result.get("example"):
        lines.append("This is the invented example business; set up the real profile before importing anything.")
    elif result.get("missing"):
        lines.append("Still to set up: %s." % ", ".join(result["missing"]))
    links = [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]
    shown = [("%s: %s" % (n, u)) if u else n for n, u in links if n.endswith((".csv", ".md"))]
    if shown:
        lines.append("Files: " + "; ".join(shown))
    lines.append("Import it in Google Ads Editor (Account, Import, From file). Conversion tracking first; a person turns it on.")
    return "\n".join(lines)
