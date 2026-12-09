"""link_prospects: where an honest link could come from for the business, ranked, each with the person to write to
and the live page to offer (Scout's workflow, team/roster.yaml).

The sweep (agents/autopilot/inbound_links.py sweep(), the same one the inbound_link_prospects stage runs) has
three sources:
  * Google searches through SerpApi for each searched kind in the service area (inbound/links.py: local reporters
    for a data story, resource pages, referral partners, buyers lists, unlinked mentions, contributor sites,
    podcasts, associations, and local sponsor pages, which cost money and are the owner's call);
  * the pages AI answers cite for our seller questions (the newest AI visibility check, free; else a few Google
    AI Mode questions inside the search cap);
  * the links the three rivals share: sites linking to two or more of them and not to us (DataForSEO's domain
    intersection, three rival pairs), each read once and typed.
Each page is read once with robots.txt respected; what sells posts, link farms, spam topics, our own site and the
rivals' own sites are left out; the rest is scored 0 to 100 (DataForSEO's authority when it is set up, else free
hints; a sponsor page by fit and nearness only), one prospect and one person a site, matched to a live page the
business can offer. A prospect with no fitting page waits as "needs an asset", naming the page that would unlock
it. Contributor sites are capped at contributor_per_month new a month (2).

Money: at most max_searches SerpApi searches (30), max_pages page reads (60) and max_usd of DataForSEO ($0.50) a
run, from the ask, then the inbound_link_prospects block, then the profile's links block, inside the inbound
team's day caps. On a dry or free box it pays only when the task is live or INBOUND_SPEND_WHEN_DRY=1; otherwise it
reads what is cached and free and says what it would search and spend. It writes the link ledger (the team's own
record: found, or waiting for an asset) and never an account; nothing is emailed from here.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from .. import config
from ..autopilot import inbound_links as il
from ..autopilot import inbound_seo as seo
from inbound import history  # noqa: E402  (src/ is on the path; inbound_seo makes sure)
from inbound.serp import SearchBudget  # noqa: E402

NAME = "link_prospects"
FIELDS = il.FIELDS


def may_spend(task: dict) -> bool:
    """A dry or free box pays for a search or a DataForSEO call only on a live task or INBOUND_SPEND_WHEN_DRY=1."""
    return config.task_live(task) or (os.environ.get("INBOUND_SPEND_WHEN_DRY") or "").strip().lower() in (
        "1", "true", "yes", "on")


def _cached_serp():
    """A searcher that answers from its cache only: a search it would have to pay for is refused, never made."""
    def refuse(engine: str, usd: float) -> None:
        raise SearchBudget("this box does not spend on an ask (dry); only cached answers were read")
    refuse.count = {"n": 0}          # type: ignore[attr-defined]
    if seo.SERP is not None:
        seo.SERP.on_search = refuse
        return seo.SERP, refuse
    from inbound.serp import SerpApi
    return SerpApi(cache_dir=history.files_dir("serp_cache"), cache_hours=168, on_search=refuse), refuse


def run(task: dict) -> dict:
    folder = seo.run_folder(NAME, task)
    files = folder / "files"
    base = {"run_dir": str(folder)}
    p = il.load_profile()
    gap = seo.profile_gap(p, ("business.site", "service_area.counties or cities"))
    if gap:
        return dict(base, ok=False, problem=gap)
    st = il.sweep_settings(seo.stage_block(il.PROSPECT_STAGE), il.task_inputs(task), p)
    now = datetime.now(timezone.utc)
    spend = may_spend(task)
    if spend:
        serp, cb = seo.serp_client(NAME, st["max_searches"])
        if not serp.ready():
            return dict(base, ok=False, problem="the SerpApi key has not been set up (SERPAPI_KEY), so nothing was searched")
        dfs = il.dfs_client(NAME, st["max_usd"])          # the rivals' links and every prospect's authority
    else:
        serp, cb = _cached_serp()
        dfs = None
    res = il.sweep(p, st, serp=serp, cb=cb, dfs=dfs, now=now, dry=not spend, label=NAME)
    seo.book_task(task, res["usd"], "link prospects, %d searches and %d DataForSEO calls" % (
        res["searches"], res["dfs_calls"]))
    base.update(searches=res["searches"], usd=res["usd"], dfs_calls=res["dfs_calls"])
    would = []
    if not spend:
        plan = il.sweep_plan(p, st, now)
        would = ["This box does not spend on an ask (dry): %d cached search answer%s read, %d not cached. On a live "
                 "box, or with INBOUND_SPEND_WHEN_DRY=1, the sweep would run %d searches (about $%.2f)%s." % (
                     res["answers"], "" if res["answers"] == 1 else "s", res["uncached"], plan["searches"],
                     plan["search_usd"], (" and %d DataForSEO calls (about $%.2f)" % (plan["pairs"] + 2, plan["dfs_usd"]))
                     if plan["dfs_ready"] else "")]
        if not res["ranked"]:
            head, lines = il.plan_lines(plan, st)
            return dict(base, ok=True, head="Nothing to read without spending. " + head, lines=would + lines,
                        problems=[], files=[], pages=res["pages"], prospects=0, emailable=0, waiting={}, already=[])
    if spend and not res["ranked"] and res["problems"] and not res["answers"]:
        return dict(base, ok=False, problem=res["problems"][-1])
    rep = il.sweep_report(p, res, st, files, now, task_id=int(task.get("id") or 0))
    return dict(base, ok=True, head=rep["head"], lines=would + rep["lines"], problems=res["problems"],
                files=rep["files"], pages=res["pages"], prospects=len(res["ranked"]), emailable=rep["emailable"],
                waiting=rep["waiting"], already=rep["already"], sponsors=rep["sponsors"],
                contributors=res["new_contributors"])


def render(task: dict, result: dict) -> str:
    return seo.render_result(task, result, "Link prospects")
