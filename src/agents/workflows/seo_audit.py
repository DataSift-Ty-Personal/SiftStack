"""seo_audit: the website crawled and checked for what local search needs, with the fixes in order (Scout's
workflow, team/roster.yaml).

The crawl (inbound/siteaudit.py) reads robots.txt and obeys it, stays on the site's own host, stops at the
inbound_site_health stage's max_pages (60) and waits between pages. Each page: title, description, one H1,
canonical, noindex, words, images without alt text, structured data, the phone it prints against the
business's own, click-to-call, consent language by a lead form. Site wide: robots.txt, sitemap.xml, HTTPS,
duplicate titles and descriptions, broken links, and the doorway check on location pages (half their
text shared with a sibling, or fewer than five local facts, reads as a city-name swap). Then PageSpeed on
the home page (mobile) and the home page's structured data.

Round 4 (2026-12-07): each money page (home, service, area, situation) with its kind and its first fix from the
page tune-up's checks (inbound/onpage.py), the pages no other page links to from its copy and the internal
links worth adding first (inbound/linkgraph.py), in page_fixes.csv and internal_links.csv. A crawl of the
business's own site is kept for the six-month page checks.

A web address in the ask (details) audits that site instead of the profile's, which is how a competitor's
site is read. Free: the crawl is plain web requests and PageSpeed needs no key. It writes nothing anywhere
but the inbound team's own files.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from .. import store
from ..autopilot import inbound_seo as seo

NAME = "seo_audit"
URL_RX = re.compile(r"https?://[^\s<>|]+", re.I)


def run(task: dict) -> dict:
    folder = seo.run_folder(NAME, task)
    files = folder / "files"
    base = {"run_dir": str(folder)}
    p = seo.load_profile()
    m = URL_RX.search(str(store.payload_of(task).get("details") or ""))
    site = m.group(0).rstrip(".,)>") if m else str(((p or {}).get("business") or {}).get("site") or "")
    if not m:
        gap = seo.profile_gap(p, ("business.site",))
        if gap:
            return dict(base, ok=False, problem=gap)
    if not site:
        return dict(base, ok=False, problem="business.site has not been set up in the inbound profile, and the ask named no site")
    st = seo.settings(seo.stage_block(seo.STAGE_IDS["sitehealth"]), "sitehealth")
    own = str(((p or {}).get("business") or {}).get("site") or "")
    # The profile's phone and areas are checked only on the business's own site: on anyone else's site every
    # page would read as printing "a phone that is not the business phone".
    mine = bool(seo.business_name(p)) and bool(own) and seo.nap.domain(site) == seo.nap.domain(own)
    # PageSpeed's keyless quota often refuses (HTTP 429); a run that may spend reads the same Lighthouse scores
    # through DataForSEO instead, about half a cent.
    from .keyword_map import may_spend
    lab = seo.dataforseo_lab("seo audit") if may_spend(task) else None
    check = seo.site_check(site, p if mine else {}, max_pages=int(st["max_pages"]), delay_s=float(st["delay_s"]),
                           speed=True, lab=lab)
    if not check["ok"]:
        return dict(base, ok=False, problem=check["reason"], site=site)
    audit = check["audit"]
    if mine:
        seo.save_crawl(audit, site, datetime.now(timezone.utc).date().isoformat())
    seo.write_json(files / "site_audit.json", {"site": site, "audit": audit, "speed": check.get("speed"),
                                               "home_schema": {k: v for k, v in (check.get("schema") or {}).items()
                                                               if k != "nodes"}})
    seo.write_csv(files / "site_pages.csv", seo.pages_rows(audit), ["url", "status", "title", "words", "schema", "issues"])
    (files / "site_fixes.txt").write_text("\n".join("%d. %s" % (i, f) for i, f in enumerate(check["fixes"], 1)) + "\n",
                                          encoding="utf-8")
    names = ["site_fixes.txt", "site_pages.csv", "site_audit.json"]
    review, review_problem = None, ""
    try:
        review = seo.page_review(audit["pages"], p if mine else {})
        seo.write_csv(files / "page_fixes.csv", review["rows"], seo.PAGE_FIELDS)
        from inbound import linkgraph
        seo.write_csv(files / "internal_links.csv", review["plan"]["suggestions"], linkgraph.ROW_FIELDS)
        names += ["page_fixes.csv", "internal_links.csv"]
    except Exception as exc:  # noqa: BLE001  (the page review is extra: the audit stands without it)
        review_problem = "the page review could not run (%s)" % str(exc)[:100]
    lines = ["%d. %s" % (i, f) for i, f in enumerate(check["fixes"][:7], 1)] or ["Nothing to fix on the pages crawled."]
    lines += list((review or {}).get("lines") or [])
    sp = check.get("speed") or {}
    if sp.get("error"):
        lines.append("PageSpeed: %s." % sp["error"])
    elif sp.get("scores"):
        s = sp["scores"]
        lines.append("%s, mobile: performance %s, SEO %s, accessibility %s of 100." % (
            "Lighthouse through DataForSEO (PageSpeed refused)" if sp.get("source") else "PageSpeed",
            s.get("performance", "?"), s.get("seo", "?"), s.get("accessibility", "?")))
    sch = check.get("schema") or {}
    if sch.get("ok"):
        lines.append("The home page carries %s." % (", ".join(sorted(set(sch["types"]))) + " markup" if sch.get("types")
                                                     else "no structured data (schema_markup builds it)"))
    door = audit.get("doorway")
    if door:
        lines.append("Location pages: %s." % door.get("verdict"))
    head = "Site audit of %s: %d page%s crawled, %d fix%s in order." % (
        seo.nap.domain(site), audit["crawled"], "" if audit["crawled"] == 1 else "s", len(check["fixes"]),
        "" if len(check["fixes"]) == 1 else "es")
    if not mine:
        lines.append("Not the business's own site, so its phone and service area were not checked against the profile.")
    out = dict(base, ok=True, head=head, lines=lines, files=names, site=site, crawled=audit["crawled"], fixes=check["fixes"],
               own_site=mine, money_pages=[{k: m_[k] for k in ("url", "type", "top_fix")} for m_ in (review or {}).get("money") or []],
               orphans=list(((review or {}).get("plan") or {}).get("orphans") or []))
    if review_problem:
        out["problems"] = [review_problem]
    return out


def render(task: dict, result: dict) -> str:
    return seo.render_result(task, result, "The site audit")
