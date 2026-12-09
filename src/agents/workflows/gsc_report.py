"""gsc_report: Search Console for a period (Scout's workflow, team/roster.yaml).

What people searched before they reached the site, from Google's own data (inbound/gsc.py): clicks,
impressions, click rate and average position beside the period before; the searches sitting in positions
8 to 20 with real impressions (one good page update from page one); the searches that name a place in the
service area or say near me; the biggest movers; and the searches two or three pages split, each turned into
a decision (gsc.cannibal_decisions, round 4): a sure one says what to do ("do this"), an unsure one goes to a
person with the numbers ("a person decides"). The site's last crawl, when one is kept, lets each split page
be judged by what it says, not only its address.

Needs the inbound Google sign-in (deploy/inbound_google_connect.py, scope webmasters.readonly) and the
property in INBOUND_GSC_SITE or business.gsc_site. Search Console data settles about three days late, so a
period ends three days ago. Free; it writes nothing anywhere.
"""
from __future__ import annotations

from .. import store
from ..autopilot import inbound_seo as seo
from inbound import gsc  # noqa: E402  (src/ is on the path; inbound_seo makes sure)

NAME = "gsc_report"


def days_of(raw) -> int:
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    try:
        n = int(digits) if digits else 28
    except ValueError:
        n = 28
    return max(7, min(480, n))


def run(task: dict) -> dict:
    folder = seo.run_folder(NAME, task)
    files = folder / "files"
    inputs = store.payload_of(task).get("inputs") or {}
    days = days_of(inputs.get("days"))
    base = {"run_dir": str(folder), "days": days}
    p = seo.load_profile()
    gap = seo.profile_gap(p)
    if gap:
        return dict(base, ok=False, problem=gap)
    g = seo.google()
    gap = seo.gsc_gap(p, g)
    if gap:
        return dict(base, ok=False, problem=gap)
    crawl = seo.last_crawl(str(((p or {}).get("business") or {}).get("site") or ""))
    d = seo.gsc_data(g, gsc.site_of(p), p, days=days, top=5, crawl_pages=(crawl or {}).get("pages"))
    if not d["ok"]:
        return dict(base, ok=False, problem=d["reason"])
    seo.write_csv(files / "search_queries.csv", d["rows"], ["query", "clicks", "impressions", "ctr", "position"])
    seo.write_csv(files / "striking_distance.csv", d["striking"], ["query", "clicks", "impressions", "ctr", "position"])
    names = ["search_queries.csv", "striking_distance.csv"]
    decisions = d.get("decisions") or []
    if decisions:
        seo.write_csv(files / "split_searches.csv", gsc.decision_rows(decisions), gsc.DECISION_FIELDS)
        names.append("split_searches.csv")
    t = d["totals"]
    head = "Search Console, the last %d days: %s clicks and %s impressions." % (
        days, "{:,}".format(int(t["clicks"])), "{:,}".format(int(t["impressions"])))
    return dict(base, ok=True, head=head, lines=seo.gsc_lines(d, top=5), files=names, totals=t, start=d["start"],
                end=d["end"], decisions=[{k: x[k] for k in ("query", "decision", "confidence", "sure", "fix")}
                                         for x in decisions[:10]])


def render(task: dict, result: dict) -> str:
    return seo.render_result(task, result, "The Search Console report")
