"""page_tuneup: one page checked against the rules for its type and its main keyword, the fixes in order with the
exact current text and a suggested change (Scout's workflow, round 4, 2026-12-07, team/roster.yaml).

In: a page address (inputs url, or the first web address in the ask), or a keyword (inputs keyword): with only a
keyword, the keyword map's page for it (inbound/fanout.py, when the map exists). A keyword given with an address
is the keyword the page is checked for; otherwise the main keyword comes from the keyword map, then Search
Console, then the page's H1, and the answer says which.

What it reads, all free and read only: the page itself (robots.txt obeyed, the crawl's user agent), a short crawl
of the same site (at most 30 pages, a wait between pages) for the sibling pages and the links in, and, on the
business's own site with the inbound Google sign-in, the page's Search Console searches and Google's URL
Inspection (indexed or not, the canonical Google chose, the last crawl). A second web address on another site in
the ask is read as a rival's matching page, for the "another city" test and the word floor.

Out: the page's type with the evidence, its main keyword with the source, the findings in order (inbound/
onpage.py), a markdown report and a CSV. It writes nothing to the site or any account.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from .. import store
from ..autopilot import inbound_seo as seo
from inbound import gsc, nap, onpage, siteaudit  # noqa: E402  (src/ is on the path; inbound_seo makes sure)

NAME = "page_tuneup"
URL_RX = re.compile(r"https?://[^\s<>|]+", re.I)
SHORT_CRAWL = 30           # TASK_I round 4: the siblings and the links in come from a short crawl of 30 pages
MAX_RIVALS = 2
SHOW = 9


def page_for_keyword(keyword: str, rows: list[dict], site: str = "") -> str:
    """The keyword map's page for a keyword: the row naming it exactly (its main row first), else one that holds
    it in close form; '' when the map has no page for it."""
    k = (keyword or "").strip().lower()
    cands = [r for r in rows or [] if isinstance(r, dict) and r.get("target_url")]
    exact = [r for r in cands if str(r.get("keyword") or "").strip().lower() == k]
    near = [r for r in cands if onpage.holds(str(r.get("keyword") or ""), keyword) or onpage.holds(keyword, str(r.get("keyword") or ""))]
    for pool in (exact, near):
        if pool:
            pool.sort(key=lambda r: (not r.get("main"), -float(r.get("priority") or 0)))
            u = str(pool[0]["target_url"]).strip()
            if u.startswith("/") and site:
                u = site.rstrip("/") + u
            return u
    return ""


def _root(url: str) -> str:
    u = urlparse(url)
    return "%s://%s/" % (u.scheme or "https", u.netloc)


def _slug(url: str) -> str:
    path = urlparse(url).path.strip("/") or "home"
    return re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-")[:50] or "page"


def run(task: dict) -> dict:
    folder = seo.run_folder(NAME, task)
    files = folder / "files"
    payload = store.payload_of(task)
    inputs = payload.get("inputs") or {}
    details = str(payload.get("details") or "")
    base = {"run_dir": str(folder)}
    p = seo.load_profile()
    own = str(((p or {}).get("business") or {}).get("site") or "")
    found = [u.rstrip(".,)>") for u in URL_RX.findall(details)]
    url = str(inputs.get("url") or "").strip() or (found[0] if found else "")
    keyword = str(inputs.get("keyword") or "").strip()
    rows_map = onpage.load_keyword_map()
    if not url and keyword:
        url = page_for_keyword(keyword, rows_map, own)
        if not url:
            return dict(base, ok=False, problem="the keyword map has no page for '%s': ask with the page's address, or "
                        "build the keyword map first (keyword_map)" % keyword)
    if not url:
        return dict(base, ok=False, problem="page_tuneup needs a page address (url) or a keyword the keyword map has a "
                                           "page for")
    if url.startswith("/"):
        if not own:
            return dict(base, ok=False, problem="a path needs business.site in the inbound profile to know whose site it is")
        url = own.rstrip("/") + url
    mine = bool(own) and bool(seo.business_name(p)) and nap.domain(url) == nap.domain(own)
    prof_used = p if mine else {}
    s = seo.http()
    page = siteaudit.fetch_page(url, session=s, profile=prof_used)
    if page.get("blocked"):
        return dict(base, ok=False, problem="robots.txt asks crawlers not to read %s, so it was not read" % url)
    if not int(page.get("status") or 0):
        return dict(base, ok=False, problem="the page could not be read (%s)" % "; ".join(page.get("issues") or [])[:160])
    not_checked: list[str] = []
    delay = float(seo.CRAWL_DELAY) if seo.CRAWL_DELAY is not None else 0.6
    try:
        siblings = siteaudit.crawl(_root(page["url"]), max_pages=SHORT_CRAWL, delay_s=delay, session=s,
                                   profile=prof_used)["pages"]
    except Exception as exc:  # noqa: BLE001  (the page is still checked; only the comparisons are lost)
        siblings = []
        not_checked.append("the sibling pages: the site's short crawl did not run (%s)" % str(exc)[:80])
    gsc_rows, insp = None, None
    if mine:
        g = seo.google()
        gap = seo.gsc_gap(p, g)
        if gap:
            not_checked.append("its Search Console searches and Google's index status (%s)" % gap)
        else:
            prop = gsc.site_of(p)
            try:
                start, end = gsc.window(28)
                rows = gsc.query(g, prop, start, end, ("query", "page"), row_limit=5000)
                me = siteaudit.url_key(page["url"])
                gsc_rows = [r for r in rows if siteaudit.url_key(str(r.get("page") or "")) == me]
            except Exception as exc:  # noqa: BLE001
                not_checked.append("its Search Console searches (%s)" % str(exc)[:100])
            insp = gsc.inspect(g, prop, page["url"])
    else:
        not_checked.append("the business phone and service area: not the business's own site")
    rivals = []
    for u in found[1:]:
        if len(rivals) >= MAX_RIVALS or nap.domain(u) == nap.domain(page["url"]):
            continue
        rp = siteaudit.fetch_page(u, session=s, profile={})
        if int(rp.get("status") or 0) and int(rp.get("status") or 0) < 400:
            rivals.append(rp)
    a = onpage.audit(page, prof_used, keyword=keyword, keyword_map=rows_map, gsc_rows=gsc_rows, siblings=siblings,
                     rival_pages=rivals, inspection=insp)
    a["not_checked"] = not_checked + a["not_checked"]
    slug = _slug(page["url"])
    report = onpage.report(page, a["findings"], ptype=a["type"], evidence=a["type_evidence"], keyword=a["keyword"],
                           source=a["keyword_source"], not_checked=a["not_checked"], inspection=insp)
    (files / ("tuneup_%s.md" % slug)).write_text(report + "\n", encoding="utf-8")
    seo.write_csv(files / ("tuneup_%s.csv" % slug), onpage.rows(a["findings"], page["url"]), onpage.ROW_FIELDS)
    f = a["findings"]
    first = sum(1 for x in f if x["severity"] == "fix first")
    head = ("Page tune-up of %s: %d fix%s in order%s." % (page["url"], len(f), "" if len(f) == 1 else "es",
                                                         (", %d to fix first" % first) if first else "")
            if f else "Page tune-up of %s: nothing to fix against the checks for its type." % page["url"])
    lines = ["Type: %s (%s)." % (onpage.TYPE_WORDS.get(a["type"], a["type"]), a["type_evidence"]),
             "Main keyword: '%s' (from %s)." % (a["keyword"], a["keyword_source"]) if a["keyword"] else
             "Main keyword: none (%s)." % a["keyword_source"]]
    if insp:
        lines.append(gsc.inspect_line(insp))
    for i, x in enumerate(f[:SHOW], 1):
        lines.append("%d. [%s] %s Now: %s. Change: %s" % (i, x["severity"], x["what"], x["current"][:120].rstrip("."),
                                                         x["suggestion"][:220]))
    if len(f) > SHOW:
        lines.append("And %d more in the report." % (len(f) - SHOW))
    if a["not_checked"]:
        lines.append("Not checked: %s." % "; ".join(a["not_checked"][:3]))
    return dict(base, ok=True, head=head, lines=lines, files=["tuneup_%s.md" % slug, "tuneup_%s.csv" % slug],
                url=page["url"], type=a["type"], keyword=a["keyword"], keyword_source=a["keyword_source"],
                findings=f, own_site=mine, inspected=bool(insp and not insp.get("error")))


def render(task: dict, result: dict) -> str:
    return seo.render_result(task, result, "The page tune-up")
