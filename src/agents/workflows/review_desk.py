"""review_desk: the reviews against the competitors, and a drafted reply for every review still waiting,
staged for a person to release (Scout's workflow, team/roster.yaml).

The reviews come from the Business Profile API when it is connected, else SerpApi's public reviews by
the place id (up to three pages). The count, the average, the pace over 90 days and the share replied are
set beside the businesses holding the map pack at the business's spot (one more search).

Every review with no reply, and no draft already staged, gets one: the model when there is a key and the
inbound day cap allows, held to the review rules in code (first name only; nothing about the house, the
street, the price or why they sold; no link, no incentive), else the safe template. The drafts are staged
as one review_reply batch stamped with the stage inbound_review_watch, so it releases where the review
watch's own batches do (agents/release.py), never as this workflow's name. A release posts each reply
through the API when it can, else hands it over to paste by hand. Nothing is posted from here.
"""
from __future__ import annotations

from ..autopilot import inbound_seo as seo
from inbound import rankgrid, reviews  # noqa: E402  (src/ is on the path; inbound_seo makes sure)

NAME = "review_desk"
MAX_DRAFTS = 15


def run(task: dict) -> dict:
    folder = seo.run_folder(NAME, task)
    files = folder / "files"
    base = {"run_dir": str(folder)}
    p = seo.load_profile()
    gap = seo.profile_gap(p)
    if gap:
        return dict(base, ok=False, problem=gap)
    got = seo.read_reviews(p, allow_search=True, label=NAME, max_searches=3, max_pages=3)
    usd, searches = float(got.get("usd") or 0.0), int(got.get("searches") or 0)
    if got.get("error"):
        seo.book_task(task, usd, "review desk, %d searches" % searches)
        return dict(base, ok=False, problem=got["error"])
    rows = got["rows"]
    stats = reviews.stats(rows)
    count = int(got.get("count") or stats["count"])
    average = got.get("average") if got.get("average") is not None else stats.get("average")
    theirs = []
    where = seo.spot(p)
    if where:
        serp, cb = seo.serp_client(NAME, 1)
        if serp.ready():
            pack = seo.map_pack(serp, seo.main_keywords(p, 1), where[0], where[1], 13, rankgrid.Target.from_profile(p), depth=5)
            theirs = [{"name": l["name"], "reviews": l.get("reviews"), "rating": l.get("rating")} for l in seo.pack_leaders(pack, 3)]
            n2, usd2 = seo.searches_cost(serp, cb)
            searches, usd = searches + n2, usd + usd2
    name, sender = seo.business_name(p), seo.sender_of(p)
    waiting = sorted([r for r in rows if not r.get("replied")], key=lambda r: str(r.get("at") or ""), reverse=True)
    todo = [r for r in waiting if not seo.staged_reply(r["id"])]
    items, held = [], 0
    for r in todo[:MAX_DRAFTS]:
        d = seo.reply_draft(r, name, sender, allow_model=True)
        usd += float(d.get("usd") or 0.0)
        if d["problems"]:
            held += 1
            continue
        items.append(seo.reply_item(r, d, got["via"], got.get("place") or ""))
    seo.book_task(task, usd, "review desk, %d searches and %d drafts" % (searches, len(items)))
    bid = seo.stage_replies(seo.REVIEW_STAGE, items) if items else 0
    made = []
    if items:
        seo.write_csv(files / "review_replies.csv", items, ["author_first", "rating", "at", "excerpt", "reply", "source"])
        made.append("review_replies.csv")
    lines = [seo.stats_line(stats, count, average)]
    lines += [seo.sentence(x) for x in reviews.gap({"count": count, "average": average, "per_month": stats.get("per_month")},
                                                   theirs)]
    if theirs:
        lines.append("The map pack here: " + "; ".join("%s, %s reviews, %s stars" % (t["name"], t.get("reviews") or 0,
                                                                                   t.get("rating") or "no") for t in theirs) + ".")
    staged_before = len(waiting) - len(todo)
    if staged_before:
        lines.append("%d waiting review%s already have a draft staged for release." % (staged_before, "" if staged_before == 1 else "s"))
    for it in items[:5]:
        lines.append("%s, %d star%s (%s): \"%s\"" % (it["author_first"] or "A reviewer", it["rating"],
                                                    "" if it["rating"] == 1 else "s", seo._short(it["at"]) or "no date",
                                                    it["reply"][:140]))
    if held:
        lines.append("%d review%s got no draft that passed the review rules; reply to %s by hand." % (
            held, "" if held == 1 else "s", "it" if held == 1 else "them"))
    if len(todo) > MAX_DRAFTS:
        lines.append("%d more wait; ask again to draft the next %d." % (len(todo) - MAX_DRAFTS, MAX_DRAFTS))
    if bid:
        head = "Reviews: %d waiting for a reply; %d repl%s drafted and staged as batch %d (release batch %d to post them)." % (
            len(waiting), len(items), "y" if len(items) == 1 else "ies", bid, bid)
    else:
        head = "Reviews: %d waiting for a reply%s." % (len(waiting), "" if waiting else ", nothing to draft")
    return dict(base, ok=True, head=head, lines=lines, files=made, batch=bid, drafted=len(items), waiting=len(waiting),
                searches=searches, usd=round(usd, 4), via=got["via"])


def render(task: dict, result: dict) -> str:
    return seo.render_result(task, result, "The review desk")
