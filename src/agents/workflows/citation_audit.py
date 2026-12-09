"""citation_audit: the business's listings across the directories that matter, and every page printing its
phone, checked for the same name, phone and website (Scout's workflow, team/roster.yaml).

One search a directory (site:<directory> "<business name>"), plus one web-wide search for the phone that
leaves out the business's own site, which finds a listing under an old or misspelled name, the duplicates
that split prominence (inbound/citations.py). Each hit's title and snippet are read for a name and a phone
and compared with the profile. A listing the search cannot see is reported as not found, never as missing
for certain: some directories hide listings from Google, so those are checked by hand. Data aggregators
(Data Axle, the TransUnion profile that was Neustar Localeze, Foursquare) feed hundreds of smaller sites
and are listed for a person to check.

Money: about 15 SerpApi searches, capped by the inbound_citations stage's max_searches (20) and the inbound
team's day caps. It writes nothing; claiming and fixing listings is a person's job.
"""
from __future__ import annotations

from ..autopilot import inbound_seo as seo
from inbound import citations, spendcap  # noqa: E402  (src/ is on the path; inbound_seo makes sure)

NAME = "citation_audit"


def run(task: dict) -> dict:
    folder = seo.run_folder(NAME, task)
    files = folder / "files"
    base = {"run_dir": str(folder)}
    p = seo.load_profile()
    gap = seo.profile_gap(p, ("business.phone",))
    if gap:
        return dict(base, ok=False, problem=gap)
    st = seo.settings(seo.stage_block(seo.STAGE_IDS["citations"]), "citations")
    truth = seo.citation_truth(p)
    cap = int(st["max_searches"])
    planned = min(seo.citation_searches(truth, bool(st["phone_search"])), cap)
    left = spendcap.searches_left()
    if left < planned:
        return dict(base, ok=False, problem="the inbound team has %d SerpApi searches left today and the check needs %d; "
                                            "ask again tomorrow" % (left, planned))
    serp, cb = seo.serp_client(NAME, cap)
    if not serp.ready():
        return dict(base, ok=False, problem="the SerpApi key has not been set up (SERPAPI_KEY), so the listings were not checked")
    result = citations.audit(serp, truth, include_phone_search=bool(st["phone_search"]))
    n, usd = seo.searches_cost(serp, cb)
    seo.book_task(task, usd, "citation audit, %d searches" % n)
    rows = result["rows"] + [{"directory": "(our phone elsewhere)", "status": "stray", "url": s["url"], "why": s["why"]}
                             for s in result["stray"]]
    seo.write_csv(files / "listings.csv", rows, ["directory", "status", "url", "similar", "issues", "why", "error"])
    c = result["counts"]
    if not (c["listed"] or c["inconsistent"] or c["not found"]) and (c["error"] or c["not checked"]):
        return dict(base, ok=False, problem="no directory could be checked (%s)" % (
            result.get("stopped") or next((r.get("error") for r in result["rows"] if r.get("error")), "") or "no answers")[:160],
            searches=n, usd=usd)
    lines = citations.summary(result)[1:10]
    if result.get("stopped"):
        lines.append("Stopped early (%s); the rest were not checked." % result["stopped"][:120])
    head = "Listings check for %s: consistent on %d director%s, different on %d, not found on %d." % (
        truth["name"], c["listed"], "y" if c["listed"] == 1 else "ies", c["inconsistent"], c["not found"])
    return dict(base, ok=True, head=head, lines=lines, files=["listings.csv"], counts=c, stray=len(result["stray"]),
                searches=n, usd=usd)


def render(task: dict, result: dict) -> str:
    text = seo.render_result(task, result, "The listings check")
    if result.get("ok"):
        text += "\nPaid %d searches (about $%.2f). Claiming and fixing a listing is done by hand." % (
            int(result.get("searches") or 0), float(result.get("usd") or 0))
    return text
