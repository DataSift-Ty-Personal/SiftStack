"""internal_links: the site's internal links, the pages no other page links to, and the links worth adding with the
real sentence and the exact words to link (Scout's workflow, round 4, 2026-12-07, team/roster.yaml).

The site is crawled the way the site check crawls it (robots.txt obeyed, its own host only, a wait between pages),
up to inputs max_pages, else the profile's seo.max_pages, else 60. inbound/linkgraph.py then builds the link graph
from each page's own copy (the menu, header, footer and sidebar, and links nearly every page carries, left out)
and plans the links: every money page (home, service, area, situation) and every orphan, money pages first, the
keyword map's searches for each page as the words to link when the map exists, at most 3 new links on one page and
8 to one page, each further link to the same page worth 0.75 of the last.

Files: internal_links.csv (source, anchor, sentence, target, score) and orphans.csv (each orphan with the best
page to link from and the words). A web address in the ask plans that site instead. Free; it changes nothing on
the site (a person places each link) and writes nothing anywhere but the inbound team's own files.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from .. import store
from ..autopilot import inbound_seo as seo
from inbound import linkgraph, nap, onpage, siteaudit  # noqa: E402  (src/ is on the path; inbound_seo makes sure)

NAME = "internal_links"
URL_RX = re.compile(r"https?://[^\s<>|]+", re.I)
DEFAULT_PAGES = 60          # TASK_I round 4: max_pages from the profile, default 60


def max_pages_of(inputs: dict, p: dict) -> int:
    raw = inputs.get("max_pages") or (((p or {}).get("seo") or {}).get("max_pages"))
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    try:
        n = int(digits) if digits else DEFAULT_PAGES
    except ValueError:
        n = DEFAULT_PAGES
    return max(1, min(400, n))


def run(task: dict) -> dict:
    folder = seo.run_folder(NAME, task)
    files = folder / "files"
    payload = store.payload_of(task)
    inputs = payload.get("inputs") or {}
    base = {"run_dir": str(folder)}
    p = seo.load_profile()
    m = URL_RX.search(str(inputs.get("site") or "") + " " + str(payload.get("details") or ""))
    site = m.group(0).rstrip(".,)>") if m else str(((p or {}).get("business") or {}).get("site") or "")
    if not m:
        gap = seo.profile_gap(p, ("business.site",))
        if gap:
            return dict(base, ok=False, problem=gap)
    if not site:
        return dict(base, ok=False, problem="business.site has not been set up in the inbound profile, and the ask named no site")
    own = str(((p or {}).get("business") or {}).get("site") or "")
    mine = bool(own) and bool(seo.business_name(p)) and nap.domain(site) == nap.domain(own)
    prof_used = p if mine else {}
    limit = max_pages_of(inputs, p)
    delay = float(seo.CRAWL_DELAY) if seo.CRAWL_DELAY is not None else 0.6
    try:
        audit = siteaudit.crawl(site, max_pages=limit, delay_s=delay, session=seo.http(), profile=prof_used)
    except Exception as exc:  # noqa: BLE001  (a crawl that cannot start is said, not raised)
        return dict(base, ok=False, problem="the site could not be crawled (%s)" % str(exc)[:120], site=site)
    pages = audit["pages"]
    if mine:
        seo.save_crawl(audit, site, datetime.now(timezone.utc).date().isoformat())
    plan = linkgraph.plan(pages, onpage.load_keyword_map() if mine else [], profile=prof_used)
    seo.write_csv(files / "internal_links.csv", plan["suggestions"], linkgraph.ROW_FIELDS)
    seo.write_csv(files / "orphans.csv", linkgraph.orphan_rows(plan), linkgraph.ORPHAN_FIELDS)
    n = len(plan["suggestions"])
    if not plan["measured"]:
        lines = ["The crawl recorded no links (an empty site, or every page blocked), so no plan was made."]
    else:
        lines = linkgraph.lines(plan, top=6)
        if plan["over_in"] or plan["over_out"]:
            lines.append("Linked more than the caps (15 in, 8 out from the copy): %s." % ", ".join(
                onpage.path_of(u) for u in (plan["over_in"] + plan["over_out"])[:6]))
        if n:
            lines.append("To add one: open the source page in the site's editor, find the sentence, select the exact "
                         "words and link them to the target page. Nothing was changed on the site.")
    if audit["crawled"] >= limit:
        lines.append("The crawl stopped at its limit of %d pages; ask with a higher max_pages to read the rest." % limit)
    head = "Internal links for %s: %d page%s crawled, %d orphan%s, %d link%s worth adding." % (
        nap.domain(site), audit["crawled"], "" if audit["crawled"] == 1 else "s", len(plan["orphans"]),
        "" if len(plan["orphans"]) == 1 else "s", n, "" if n == 1 else "s")
    return dict(base, ok=True, head=head, lines=lines, files=["internal_links.csv", "orphans.csv"], site=site,
                crawled=audit["crawled"], orphans=plan["orphans"], suggestions=plan["suggestions"][:20], own_site=mine)


def render(task: dict, result: dict) -> str:
    return seo.render_result(task, result, "The internal links plan")
