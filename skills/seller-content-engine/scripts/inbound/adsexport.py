"""A Google Ads search campaign as files Google Ads Editor imports, every ad checked against the
responsive search ad rules first.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

Why Editor files and not the API: a campaign is the most expensive thing the team can make by
mistake. Editor shows every row before it posts, imports everything PAUSED, and needs no developer
token. The API path (gads.py) is for reading reports and adding negatives a person released.

Seller avatars (inbound/avatars.py): each avatar's ad group points at the page with ?a=<avatar>, so the page
says what the ad said; its exact seeds go in exact match only; and when the plan is split (campaign_plans),
the inherited, co-owned and date groups sit in their own campaign, which takes no audience lists, because
Google treats searches about a death, a divorce or debt as sensitive.

Rules checked on every responsive search ad (Google Ads editorial and RSA limits):
  3 to 15 headlines of at most 30 characters, 2 to 4 descriptions of at most 90, paths of at most 15;
  no exclamation mark in a headline, no repeated punctuation, no word in all capitals that is not an
  acronym, no phone number or email in ad text (use a call asset), no emoji, no duplicate headlines,
  keyword insertion written as {KeyWord:default} with a default that fits.
"""
from __future__ import annotations

import csv
import io
import re

from . import keywords as kw_mod, textrules

HEADLINE_MAX, DESC_MAX, PATH_MAX = 30, 90, 15
KW_INSERT = re.compile(r"\{(keyword|Keyword|KeyWord|KEYWORD):([^}]*)\}")


def _visible(text: str) -> str:
    """What an RSA line shows at most: keyword insertion counted at its default text."""
    return KW_INSERT.sub(lambda m: m.group(2), text or "")


def check_rsa(headlines: list[str], descriptions: list[str], path1: str = "", path2: str = "") -> list[str]:
    out = []
    if not 3 <= len(headlines) <= 15:
        out.append("an RSA needs 3 to 15 headlines (has %d)" % len(headlines))
    if not 2 <= len(descriptions) <= 4:
        out.append("an RSA needs 2 to 4 descriptions (has %d)" % len(descriptions))
    seen = set()
    for h in headlines:
        v = _visible(h)
        if textrules.length(v) > HEADLINE_MAX:
            out.append("headline over 30 characters: '%s' (%d)" % (h, textrules.length(v)))
        if "!" in v:
            out.append("headline with an exclamation mark: '%s'" % h)
        if v.lower() in seen:
            out.append("duplicate headline: '%s'" % h)
        seen.add(v.lower())
    for d in descriptions:
        v = _visible(d)
        if textrules.length(v) > DESC_MAX:
            out.append("description over 90 characters: '%s' (%d)" % (d, textrules.length(v)))
    for p in (path1, path2):
        if p and (textrules.length(p) > PATH_MAX or " " in p):
            out.append("display path '%s' must be one word of at most 15 characters" % p)
    for line in headlines + descriptions:
        v = _visible(line)
        if textrules.PHONE.search(v) or textrules.EMAIL.search(v):
            out.append("a phone number or email in ad text (use a call asset): '%s'" % line)
        if textrules.REPEAT_PUNCT.search(v):
            out.append("repeated punctuation: '%s'" % line)
        caps = textrules.shouting(v)
        if caps:
            out.append("all capitals in '%s' (%s)" % (line, ", ".join(caps)))
        tm = kw_mod.trademark_hit(v)
        if tm:
            out.append("a trademark in ad text ('%s'): '%s'" % (tm, line))
        for p in textrules.common_problems(v):
            if "shouts" not in p:
                out.append("%s: '%s'" % (p, line))
    return out


def fill(template: str, place: str = "", county: str = "", state: str = "") -> str:
    return (template.replace("{City}", place).replace("{County}", county).replace("{State}", state)).strip()


AUDIENCE_NOTE = ("takes no audience lists: Google treats searches about a death, a divorce or debt as sensitive, so this "
                 "campaign uses no Customer Match, no data segments and no audience expansion")


def _avatar_of(group: str) -> tuple[str, str]:
    """(avatar id, sensitive category) for an ad group; ("", "") for the core groups or when inbound/avatars.py
    is not alongside."""
    try:
        from . import avatars
    except ImportError:
        return "", ""
    aid = avatars.avatar_for_group(group)
    if aid == avatars.GENERAL:
        return "", ""
    return aid, avatars.sensitive(aid)


def with_param(url: str, param: str) -> str:
    """A URL with one more query parameter ("a=inherited"), or the URL as it is when there is none to add."""
    if not url or not param:
        return url or ""
    if "?" in url:
        return "%s&%s" % (url, param)
    rest = url.split("://", 1)[-1]
    return "%s%s?%s" % (url, "" if "/" in rest else "/", param)


def campaign_plan(profile: dict, name: str, daily_budget: float, ads: dict[str, dict], *,
                  groups: dict[str, list[str]] | None = None, final_url: str = "",
                  bid_strategy: str = "Maximize clicks", match_kinds=("phrase", "exact"),
                  exact_only=None, audience_lists: bool | None = None) -> dict:
    """Everything one search campaign needs: settings, ad groups with keywords and an RSA each,
    campaign negatives, and the problems found. ads maps ad group -> {headlines, descriptions,
    path1, path2, final_url}; a group without its own copy uses ads['default']. A seller avatar's group
    points at the page with ?a=<avatar> (the page then says what the ad said); an avatar's exact seeds go in
    exact match only (keywords.exact_only, or the set passed). audience_lists left as None is decided here: a
    campaign holding a sensitive group (a death, a relationship, money) takes none."""
    area = profile.get("service_area") or {}
    groups = groups or kw_mod.universe(profile)
    url = final_url or (profile.get("business") or {}).get("site", "")
    exact = set(exact_only) if exact_only is not None else kw_mod.exact_only(profile)
    plan = {"campaign": name, "daily_budget": round(float(daily_budget), 2), "bid_strategy": bid_strategy,
            "networks": "Google search", "status": "Paused", "languages": "en",
            "locations": ["%s, %s, United States" % (c, area.get("state", "")) for c in area.get("cities") or []]
                         + ["%s County, %s, United States" % (c.replace(" County", ""), area.get("state", ""))
                            for c in area.get("counties") or []],
            "ad_groups": [], "negatives": sorted(set(kw_mod.NEGATIVES)), "phrase_negatives": list(kw_mod.PHRASE_NEGATIVES),
            "audience_lists": bool(audience_lists), "audience_note": "" if audience_lists else AUDIENCE_NOTE,
            "problems": []}
    for g, words in groups.items():
        copy = ads.get(g) or ads.get("default")
        if not copy:
            plan["problems"].append("ad group %s has no ad copy" % g)
            continue
        problems = check_rsa(copy["headlines"], copy["descriptions"], copy.get("path1", ""), copy.get("path2", ""))
        plan["problems"].extend("%s: %s" % (g, p) for p in problems)
        aid, sensitive = _avatar_of(g)
        plan["ad_groups"].append({"name": g, "avatar": aid or "general", "sensitive": sensitive,
                                  "keywords": [m for w in words
                                               for m in kw_mod.match_types(w, ("exact",) if w in exact else match_kinds)],
                                  "headlines": copy["headlines"], "descriptions": copy["descriptions"],
                                  "path1": copy.get("path1", ""), "path2": copy.get("path2", ""),
                                  "final_url": copy.get("final_url") or (with_param(url, "a=%s" % aid) if aid else url)})
    if audience_lists is None:
        audience_lists = not any(g["sensitive"] for g in plan["ad_groups"])
    plan["audience_lists"], plan["audience_note"] = bool(audience_lists), "" if audience_lists else AUDIENCE_NOTE
    if not url:
        plan["problems"].append("no final URL (set business.site or pass final_url)")
    return plan


def campaign_plans(profile: dict, name: str, daily_budget: float, ads: dict[str, dict], *,
                   groups: dict[str, list[str]] | None = None, final_url: str = "",
                   bid_strategy: str = "Maximize clicks", match_kinds=("phrase", "exact"), split: bool = True) -> list[dict]:
    """The search plan as one campaign, or two when sensitive groups are present and split is on: the core
    campaign (the intent groups and the situations Google does not treat as sensitive) and the situations
    campaign (the inherited, co-owned and date groups, about a death, a relationship or money), which takes no
    audience lists at all. The daily budget is shared by ad group count; a person moves it on results."""
    groups = groups or kw_mod.universe(profile)
    exact = kw_mod.exact_only(profile)
    sens = [g for g in groups if _avatar_of(g)[1]]
    kw = dict(final_url=final_url, bid_strategy=bid_strategy, match_kinds=match_kinds, exact_only=exact)
    if not split or not sens or len(sens) == len(groups):
        plan = campaign_plan(profile, name, daily_budget, ads, groups=groups, audience_lists=not sens, **kw)
        return [plan]
    core = {g: w for g, w in groups.items() if g not in sens}
    situ = {g: w for g, w in groups.items() if g in sens}
    situ_daily = round(float(daily_budget) * len(situ) / len(groups), 2)
    core_daily = round(float(daily_budget) - situ_daily, 2)
    return [campaign_plan(profile, name, core_daily, ads, groups=core, **kw),
            campaign_plan(profile, "%s | Situations" % name, situ_daily, ads, groups=situ, audience_lists=False, **kw)]


def editor_csv(plan) -> str:
    """One CSV Google Ads Editor imports (Account > Import > From file): the campaign (or each campaign in a
    list), its ad groups, keywords, one RSA per group, campaign negatives and locations. Everything is Paused."""
    cols = ["Campaign", "Campaign Type", "Networks", "Budget", "Budget type", "Bid Strategy Type", "Campaign Status",
            "Languages", "Location", "Ad Group", "Ad Group Status", "Keyword", "Criterion Type", "Final URL",
            "Ad type", "Status"] + ["Headline %d" % i for i in range(1, 16)] + ["Description %d" % i for i in range(1, 5)] \
           + ["Path 1", "Path 2"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    for one in (plan if isinstance(plan, list) else [plan]):
        _editor_rows(w, one)
    return buf.getvalue()


def _editor_rows(w, plan: dict) -> None:
    c = plan["campaign"]
    w.writerow({"Campaign": c, "Campaign Type": "Search", "Networks": plan["networks"], "Budget": plan["daily_budget"],
                "Budget type": "Daily", "Bid Strategy Type": plan["bid_strategy"], "Campaign Status": "Paused",
                "Languages": plan["languages"]})
    for loc in plan["locations"]:
        w.writerow({"Campaign": c, "Location": loc})
    for n in plan["negatives"]:
        w.writerow({"Campaign": c, "Keyword": n, "Criterion Type": "Negative Broad"})
    for n in plan["phrase_negatives"]:
        w.writerow({"Campaign": c, "Keyword": n, "Criterion Type": "Negative Phrase"})
    for g in plan["ad_groups"]:
        w.writerow({"Campaign": c, "Ad Group": g["name"], "Ad Group Status": "Paused"})
        for kind, text in g["keywords"]:
            w.writerow({"Campaign": c, "Ad Group": g["name"], "Keyword": text.strip('[]"'), "Criterion Type": kind.title(),
                        "Final URL": g["final_url"]})
        row = {"Campaign": c, "Ad Group": g["name"], "Ad type": "Responsive search ad", "Status": "Paused",
               "Final URL": g["final_url"], "Path 1": g["path1"], "Path 2": g["path2"]}
        for i, h in enumerate(g["headlines"][:15], start=1):
            row["Headline %d" % i] = h
        for i, d in enumerate(g["descriptions"][:4], start=1):
            row["Description %d" % i] = d
        w.writerow(row)


def summary(plan: dict) -> list[str]:
    n_kw = sum(len(g["keywords"]) for g in plan["ad_groups"])
    lines = ["%s: %d ad groups, %d keywords, %d negatives, $%.0f a day, %s, all paused"
             % (plan["campaign"], len(plan["ad_groups"]), n_kw, len(plan["negatives"]) + len(plan["phrase_negatives"]),
                plan["daily_budget"], plan["bid_strategy"])]
    if plan.get("audience_note"):
        lines.append("%s %s." % (plan["campaign"], plan["audience_note"]))
    if plan["problems"]:
        lines.append("%d problems to fix before import, first: %s" % (len(plan["problems"]), plan["problems"][0]))
    return lines
