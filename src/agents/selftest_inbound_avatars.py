"""The seller avatars and the Meta micro setups (Penn's planning side): meta_plan, ppc_plan, keyword_plan, ad_copy,
landing_brief and seller_avatars, driven on the invented example business.

Zero network: drafting is off (no model), the keyword plan's Google Ads client is a fake that says it is not
connected, the landing page fetch and PageSpeed are fakes, and the seller seed sizing is a fake or the temp
folder's (empty) store. Its own agents database, runs folder, data folder and inbound store, set before anything
else touches them. Invented businesses, streets and numbers only (the 865-555-01xx range).
"""
from __future__ import annotations

import contextlib
import csv
import io
import json
import os
from pathlib import Path

from . import config

MINE = ("seller_avatars",)
SIZED = {"as_of": "2026-12-01", "county": "Knox County", "sample": 180, "readable": 142,
         "shares": {"landlord": 0.42, "vacant": 0.21, "repairs": 0.12, "inherited": 0.08}}
_TASK = [500]


def task(workflow: str, inputs: dict | None = None, details: str = "") -> dict:
    _TASK[0] += 1
    return {"id": _TASK[0], "agent": "ads", "workflow": workflow, "source": "slack", "slack_channel": "C1",
            "slack_thread": "1.%d" % _TASK[0], "payload": json.dumps({"inputs": inputs or {}, "details": details})}


def _no_dash(text: str) -> bool:
    return chr(0x2014) not in (text or "") and chr(0x2013) not in (text or "")


class NotConnected:
    """Stands where a gads.Ads stands for the keyword plan: not connected, so no volumes and no network."""

    def ready(self):
        return False

    def missing(self):
        return ["GOOGLE_ADS_DEVELOPER_TOKEN"]


@contextlib.contextmanager
def registered():
    """seller_avatars registered for the length of the section and put back exactly as it was (after integration
    the shared table holds it already and nothing is added)."""
    from .workflows import REGISTRY
    added = [k for k in MINE if k not in REGISTRY]
    REGISTRY.update({k: k for k in added})
    try:
        yield
    finally:
        for k in added:
            REGISTRY.pop(k, None)


def run(check, tmp: Path) -> None:
    from . import store
    base = Path(tmp) / "inbound_avatars"
    keep = (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.WORKSPACES_DIR)
    env_keys = ("INBOUND_DATA_DIR", "AGENTS_DATA_DIR", "INBOUND_DRAFTS", "INBOUND_PROFILE_JSON", "INBOUND_PAGESPEED")
    env_keep = {k: os.environ.get(k) for k in env_keys}
    config.DATA_DIR = base
    config.DB_PATH = base / "agents.db"
    config.RUNS_DIR = base / "runs"
    config.WORKSPACES_DIR = base / "workspaces"
    base.mkdir(parents=True, exist_ok=True)
    os.environ["INBOUND_DATA_DIR"] = str(base / "inbound")
    os.environ["AGENTS_DATA_DIR"] = str(base)
    os.environ["INBOUND_DRAFTS"] = "off"                  # no real model, whatever this machine's .env holds
    os.environ["INBOUND_PAGESPEED"] = "off"
    os.environ.pop("INBOUND_PROFILE_JSON", None)
    store.init()
    from inbound import gads
    from inbound import profile as profile_mod
    from .workflows import ad_copy, keyword_plan, landing_brief, meta_plan, ppc_plan, seller_avatars
    profiled = (meta_plan, ppc_plan, keyword_plan, ad_copy, seller_avatars)
    saved = (gads.CLIENT, meta_plan.SIZING, seller_avatars.SIZING, landing_brief.FETCH, landing_brief.PAGESPEED)
    try:
        example = profile_mod.load(example_ok=True)
        for m in profiled:
            m.PROFILE = example
        gads.CLIENT = NotConnected()
        landing_brief.FETCH = lambda url: (0, "", "the selftest reaches no page")
        landing_brief.PAGESPEED = lambda url: None
        with registered():
            _meta(check, example)
            _google(check, example)
            _copy(check, example)
            _page(check, example)
            _avatars(check, example)
        written = [p for p in Path(config.RUNS_DIR).rglob("*") if p.suffix in (".md", ".csv", ".json")]
        dashed = [p.name for p in written if not _no_dash(p.read_text(encoding="utf-8"))]
        check(written and not dashed, "no em or en dash in any of the %d files written (%s)" % (
            len(written), ", ".join(dashed) or "none"))
    finally:
        (gads.CLIENT, meta_plan.SIZING, seller_avatars.SIZING, landing_brief.FETCH, landing_brief.PAGESPEED) = saved
        for m in profiled:
            m.PROFILE = None
        config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.WORKSPACES_DIR = keep
        for k, v in env_keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------------------------------------------------------------------- Meta: the micro setups
def _meta(check, example: dict) -> None:
    from inbound import avatars, compliance
    from .workflows import handler, meta_plan
    print("  meta_plan: micro setups")
    meta_plan.SIZING = lambda: None

    t = task("meta_plan", {"monthly_budget": "1520"})
    r = meta_plan.run(t)
    check(r.get("ok") and r["ad_sets"] == 1 and r["bench"] == 6 and r["per_ad_set"] == 50
          and r["setups"][0]["avatar"] == "inherited" and not r["sized"]
          and r["ranked_from"] == "default order, no market data yet",
          "$1,520 a month is one micro setup at $50 a day, the first avatar in the default order, six on the bench")

    t = task("meta_plan", {"monthly_budget": "$4,560"})
    r = meta_plan.run(t)
    spec = json.loads((Path(r["run_dir"]) / "files" / "meta_plan.json").read_text(encoding="utf-8")) if r.get("ok") else {}
    md = (Path(r["run_dir"]) / "files" / "meta_plan.md").read_text(encoding="utf-8") if r.get("ok") else ""
    text = meta_plan.render(t, r) if r.get("ok") else ""
    live = spec.get("ad_sets") or []
    check(r.get("ok") and [s["avatar"] for s in r["setups"]] == ["inherited", "repairs", "general"]
          and r["setups"][-1]["control"] and r["problems"] == [],
          "$4,560 a month fills three slots: two avatars in the launch order and the control")
    check(all(a["ad"]["link"].endswith("?a=%s" % a["avatar"]) for a in live if not a["control"])
          and all("a=" not in a["ad"]["link"] for a in live if a["control"])
          and all("utm_content=%s" % a["avatar"] in a["ad"]["url_tags"] for a in live),
          "each setup's link carries its avatar for the page, and its URL tags carry it for the lead; the control carries none")
    lines = [x for a in live for x in [a["ad"]["primary_text"], a["ad"]["headline"]]]
    check(lines and all(compliance.passes(x, "meta_ad", extra={"in_housing_category": True}) for x in lines),
          "every live line passes Meta's personal attributes policy in the Housing category")
    check("the base angle with no callout" in text and "$50 a day, then $100, $150 and $200" in text
          and "Judge after about 7 days" in text and "a person turns it on" in text and _no_dash(text),
          "the answer names each setup, the ladder, when to judge and that a person turns it on")
    check("## What to film" in md and "## The ladder" in md and "Housing" in md,
          "the page a person builds from carries what to film and the ladder")
    check(handler("meta_plan") is not None, "meta_plan is a registered workflow")

    r = meta_plan.run(task("meta_plan", {"monthly_budget": "4560", "avatars": "rental, empty and pizza",
                                         "base": "pick your closing date"}))
    check(r.get("ok") and [s["avatar"] for s in r["setups"]] == ["landlord", "vacant", "general"]
          and r["base_angle"] == "closing_date" and any("Not an avatar: pizza" in n for n in r["notes"]),
          "the avatars named come first, the base angle is the one asked for, and a word that names no avatar is said")

    meta_plan.SIZING = lambda: SIZED
    r = meta_plan.run(task("meta_plan", {"monthly_budget": "3040"}))
    check(r.get("ok") and r["sized"] and [s["avatar"] for s in r["setups"]] == ["landlord", "vacant"]
          and r["ranked_from"].startswith("ranked from 142 investor purchases in Knox County"),
          "with a seller seed the slots follow the market's own investor purchases")
    meta_plan.SIZING = None
    r = meta_plan.run(task("meta_plan", {"monthly_budget": "1520"}))
    check(r.get("ok") and not r["sized"], "with no seller seed on file the default order stands (the real path, guarded)")
    r = meta_plan.run(task("meta_plan", {"monthly_budget": "1520", "avatars": "a date to sell by"}))
    check(r.get("ok") and r["setups"][0]["avatar"] == "deadline" and r["setups"][0]["review"]
          and "A person reads this callout first" in meta_plan.render(task("meta_plan"), r),
          "a callout that must be read by a person first is flagged in the answer")
    check(avatars.get("deadline")["meta"]["hook"] == "", "the date avatar has no callout that runs unread")


# ---------------------------------------------------------------------- Google: the plan and the keywords
def _google(check, example: dict) -> None:
    from inbound import avatars, compliance
    from .workflows import keyword_plan, ppc_plan
    print("  ppc_plan and keyword_plan: avatar groups")
    t = task("ppc_plan", {"monthly_budget": "1500"})
    r = ppc_plan.run(t)
    files = Path(r.get("run_dir", "")) / "files"
    plan = json.loads((files / "plan.json").read_text(encoding="utf-8")) if r.get("ok") else {}
    csv_text = (files / r["files"][0]).read_text(encoding="utf-8") if r.get("ok") else ""
    text = ppc_plan.render(t, r) if r.get("ok") else ""
    check(r.get("ok") and len(r["campaigns"]) == 2 and r["problems"] == [] and abs(r["daily"] - 49.34) < 0.01
          and abs(sum(c["daily"] for c in r["campaigns"]) - r["daily"]) < 0.011,
          "the search plan is two campaigns, core and Situations, splitting the day's budget with no problems")
    av = {a["avatar"]: a for a in r.get("avatar_groups") or []}
    check(set(av) == set(avatars.ORDER) and all(a["final_url"].endswith("?a=%s" % k) for k, a in av.items()),
          "every avatar has its own ad group whose final URL carries ?a=<avatar>")
    sens = {avatars.name_of(a) for a in avatars.ORDER if avatars.sensitive(a)}
    check(set(r.get("no_audience") or []) == sens and all(not av[a]["audience_lists"] for a in avatars.ORDER
                                                          if avatars.sensitive(a)),
          "the inherited, co-owned and date groups sit in the campaign that takes no audience lists")
    check("No audience lists on" in text and "sensitive" in text and "?a=landlord" in text and _no_dash(text),
          "the answer lists the avatar groups with their parameter and says which take no audience lists, and why")
    check("?a=coowned" in csv_text and "| Situations" in csv_text and ",Paused," in csv_text,
          "the Editor file carries both campaigns, the avatar URLs, everything paused")
    bad = [(g["name"], x) for g in plan.get("ad_groups") or [] for x in g["headlines"] + g["descriptions"]
           if not compliance.passes(x, "google_ad")]
    check(plan and not bad, "every ad line in both campaigns passes the seller rules (%s)" % (bad[:1] or "none"))
    seller = {g["name"]: g for g in plan.get("ad_groups") or []}
    echo = [x for name in ("situation_coowned", "situation_foreclosure") for x in
            seller.get(name, {}).get("headlines", []) + seller.get(name, {}).get("descriptions", [])
            if compliance.LIST_WORDS.search(x)]
    check(not echo, "the co-owned and foreclosure groups echo nothing about the situation in their ads")

    t = task("keyword_plan")
    r = keyword_plan.run(t)
    files = Path(r.get("run_dir", "")) / "files"
    rows = list(csv.DictReader(io.StringIO((files / "keywords.csv").read_text(encoding="utf-8")))) if r.get("ok") else []
    text = keyword_plan.render(t, r) if r.get("ok") else ""
    check(r.get("ok") and [a["group"] for a in r["avatars"]] == [avatars.google_group(a) for a in avatars.ORDER]
          and all(a["keywords"] > 0 for a in r["avatars"]) and r["volumes"] == 0 and "not connected" in r["note"],
          "the keyword plan has a group for every avatar, and ships with a note when Google Ads is not connected")
    exact_rows = [x for x in rows if x["match"] == "exact only"]
    check(exact_rows and all(x["phrase"] == "" and x["avatar"] for x in exact_rows)
          and any(x["avatar"] == "inherited" for x in exact_rows),
          "an avatar's exact seeds are marked exact match only, with no phrase form")
    check("One group per seller avatar" in text and "no audience lists" in text and _no_dash(text),
          "the keyword answer names the avatar groups and the ones that go in their own campaign")


# ---------------------------------------------------------------------- copy: an angle that names an avatar
def _copy(check, example: dict) -> None:
    from inbound import avatars, compliance, copybank
    from .workflows import ad_copy
    print("  ad_copy: avatar lines")
    area = copybank.area_of(example) or "your area"
    t = task("ad_copy", {"channel": "google", "angle": "rental with tenants"})
    r = ad_copy.run(t)
    text = ad_copy.render(t, r) if r.get("ok") else ""
    check(r.get("ok") and r["avatar"] == "landlord" and r["group"] == "situation_tenants" and r["url_param"] == "a=landlord"
          and r["seeds"]["phrase"] and r["problems"] == [],
          "a Google angle naming an avatar answers with that avatar's group, its seeds and its URL parameter")
    check("?a=landlord" in text and _no_dash(text), "the Google answer says the final URL carries the avatar")

    t = task("ad_copy", {"channel": "facebook", "angle": "inherited"})
    r = ad_copy.run(t)
    hook = avatars.callout("inherited", area)[0]
    check(r.get("ok") and r["avatar"] == "inherited" and r["hook"] == hook and r["primary"][0].startswith(hook)
          and not r["review"] and r["visual"],
          "a Meta angle naming an avatar answers with that avatar's lines, opening on its callout")
    check(all(compliance.passes(x, "meta_ad", extra={"in_housing_category": True}) for x in r.get("primary") or [])
          and all(compliance.passes(x, "meta_headline", extra={"in_housing_category": True}) for x in r.get("headlines") or []),
          "every avatar line shown passes Meta's personal attributes policy")
    check("Callout" in ad_copy.render(t, r), "the Meta answer shows the callout and what to film")

    r = ad_copy.run(task("ad_copy", {"channel": "meta", "angle": "a date to sell by"}))
    check(r.get("ok") and r["avatar"] == "deadline" and r["review"] and r["warnings"],
          "the date avatar's callout comes with a warning for a person to read first")
    r = ad_copy.run(task("ad_copy", {"channel": "google", "angle": "as-is no repairs"}))
    check(r.get("ok") and r["avatar"] == avatars.GENERAL and r["group"] == "as_is",
          "an angle that names no avatar is answered from the copy bank as before")


# ---------------------------------------------------------------------- the page
def _page(check, example: dict) -> None:
    from inbound import avatars
    from .workflows import landing_brief
    print("  landing_brief: avatar pages")
    os.environ["INBOUND_PROFILE_JSON"] = json.dumps(example)
    try:
        t = task("landing_brief", {"page": "a page for this market", "avatar": "deadline"})
        r = landing_brief.run(t)
        text = landing_brief.render(t, r) if r.get("ok") else ""
        md = (Path(r["run_dir"]) / "files" / r["files"][0]).read_text(encoding="utf-8") if r.get("ok") else ""
        check(r.get("ok") and r["mode"] == "brief" and r["avatar"] == "deadline" and r["callout"] and r["blocks"] == []
              and r["snippet"], "an avatar named on the ask plans that avatar's page, its copy clean, the capture snippet in")
        check("?a=deadline" in text and "A date to sell by" in text and _no_dash(text),
              "the answer says the avatar's ads link here with its parameter")
        check(avatars.DEADLINE_DISCLAIMER in md, "the date page carries its footer: not a lender, not a law firm")
        t = task("landing_brief", {"page": "sell an inherited house in Knox County"})
        r = landing_brief.run(t)
        check(r.get("ok") and r["avatar"] == "inherited" and r["headlines"][0].startswith("Sell an inherited house"),
              "a topic naming an avatar plans that avatar's page and opens with its headline")
        t = task("landing_brief", {"page": "sell my house fast in Knox County"})
        r = landing_brief.run(t)
        check(r.get("ok") and r["avatar"] == "" and "seller avatar" not in landing_brief.render(t, r),
              "a topic naming no avatar plans the general page")
    finally:
        os.environ.pop("INBOUND_PROFILE_JSON", None)


# ---------------------------------------------------------------------- seller_avatars
def _avatars(check, example: dict) -> None:
    from inbound import avatars
    from .workflows import handler, seller_avatars
    print("  seller_avatars")
    check(handler("seller_avatars") is not None, "seller_avatars is a registered workflow with run and render")
    seller_avatars.SIZING = lambda market: None
    t = task("seller_avatars")
    r = seller_avatars.run(t)
    files = Path(r.get("run_dir", "")) / "files"
    rows = list(csv.DictReader(io.StringIO((files / "seller_avatars.csv").read_text(encoding="utf-8")))) if r.get("ok") else []
    md = (files / "seller_avatars.md").read_text(encoding="utf-8") if r.get("ok") else ""
    text = seller_avatars.render(t, r) if r.get("ok") else ""
    check(r.get("ok") and r["ranked"] == avatars.ORDER and not r["sized"] and r["full"] == "inherited"
          and [x["avatar"] for x in rows] == avatars.ORDER,
          "with no seller seed the seven come in the default order, the first in full, a row each in the CSV")
    check(all("## %s (%s)" % (avatars.name_of(a), a) in md for a in avatars.ORDER),
          "the page holds every avatar's full card")
    check(text.count("\n1. ") == 1 and "\n7. " in text and "\n8. " not in text and "ask Penn for a seller seed" in text
          and "Inherited house in full" in text and _no_dash(text),
          "the answer ranks all seven, gives the first in full, and says how to rank them from the market")

    seller_avatars.SIZING = lambda market: SIZED
    t = task("seller_avatars", {"avatar": "Rental with tenants", "market": "Knox County"})
    r = seller_avatars.run(t)
    text = seller_avatars.render(t, r) if r.get("ok") else ""
    check(r.get("ok") and r["sized"] and r["ranked"][:2] == ["landlord", "vacant"] and r["full"] == "landlord"
          and "(42%)" in text and "ranked from 142" in text and "ask Penn" not in text,
          "with a seller seed the order follows the market's shares, and the avatar asked for gets its full card")
    r = seller_avatars.run(task("seller_avatars", {"avatar": "pizza"}))
    check(not r.get("ok") and "not one of the seven avatars" in r["problem"] and "Inherited house" in r["problem"],
          "a word that names no avatar is answered with the seven, not raised")
    r = seller_avatars.run(task("seller_avatars", {"avatar": "expired listings"}))
    check(not r.get("ok") and avatars.DROPPED_WHY in r["problem"],
          "an expired listing or a FSBO asked for is answered with why that seller is left out")
    r = seller_avatars.run(task("seller_avatars", {"avatar": "probate"}))
    check(r.get("ok") and r["full"] == "inherited", "probate asked for is the inherited avatar")
    from .workflows import ad_copy as _ad_copy
    r = _ad_copy.run(task("ad_copy", {"channel": "google", "angle": "FSBO sellers"}))
    check(not r.get("ok") and avatars.DROPPED_WHY in r["problem"] and "group" not in r,
          "ad copy asked for FSBO sellers is answered with why they are left out, never with the no agent group's copy")
    r = seller_avatars.run(task("seller_avatars", {"avatar": "coowned"}))
    check(r.get("ok") and r["full"] == "coowned" and r["full_card"][0] == "## Co-owned house (coowned)",
          "an avatar id asked for outright gets its full card")
    page = seller_avatars.reference_page()
    check(all("## %s (%s)" % (avatars.name_of(a), a) in page for a in avatars.ORDER)
          and sum(1 for line in page.splitlines() if line.startswith("| ") and "(`" in line) == 10
          and "| Expired listing or FSBO | left out on purpose |" in page and avatars.DROPPED_WHY in page
          and "a death in the family" in page and "your county" in page and "PLACEHOLDER" not in page and _no_dash(page),
          "the reference page for the docs holds the eleven-to-seven table (FSBO left out) and every card, with no profile needed")
