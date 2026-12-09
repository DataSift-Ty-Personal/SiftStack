"""The SEO content plan for a local home buyer: one cluster per seller avatar, what is written and what is missing,
the next 90 days, the internal links between the posts, and when a post needs a refresh.

Portable: standard library plus `from . import ...`. It reads the business's posts from inbound/videoblog.py and
the seven seller avatars from inbound/avatars.py; the market's avatar sizing (the seller seed) is passed in by the
caller, since this file never opens a data source of its own.

A cluster is one avatar's pillar page (its landing page and keyword: the page that answers the avatar's main
search) and its spokes: the questions that avatar asks, each one a video and the post made from it the same week.
The spokes come from the avatar's own video topics, the seller topic bank, the avatar's keyword seeds and, when
Search Console is connected, the searches the site already shows up for. When the keyword map exists
(inbound/fanout.py), its missing and weak question pages come first, in priority order, and so do the questions AI
answers leave the business out of (the saved content gaps, labelled so). Each spoke says whether the business
has it (published), has a draft, or is missing it. The 90-day plan fills the gaps one video a week, with the post
the same week, its Business Profile post and its Shorts, one link push a month for the best published post, and a
refresh of the top posts each quarter. The link map is the rule that holds a cluster together: every post links to
its pillar and to two siblings, and the pillar links to every post.

Nothing here writes or publishes; it is a plan for a person.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from . import avatars, content, textrules, videoblog, ytmeta

SPOKES_MAX = 8
COUNTY_AVATARS = ("inherited", "coowned", "deadline")
REFRESH_DAYS = 365            # a published post this old gets a refresh
FRESH_DAYS = 90               # a winner this old is kept fresh
PAGE_TWO = (8.0, 20.0)        # a post sitting here for a real search is worth a refresh
MIN_IMPRESSIONS = 100


def _cw(text) -> set[str]:
    return set(videoblog._content_words(text))


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / float(len(a | b)) if (a or b) else 0.0


def _place_words(profile: dict | None) -> set[str]:
    """The words of every place the business serves. A post and a spoke about the same situation can name the market
    differently ("in Knoxville", "in Knox County"), so the match leaves them out on both sides."""
    pl = content.places_of(profile or {})
    out: set[str] = set()
    for n in list(pl["counties"]) + list(pl["cities"]) + list(pl["neighborhoods"]) + [pl["state"], pl["state_name"],
                                                                                       pl["base_city"]]:
        out |= _cw(n)
    return out


def _place_for(profile: dict, aid: str) -> str:
    pl = content.places_of(profile or {})
    return content.default_place(pl, "county" if aid in COUNTY_AVATARS else "city")


def _best_seed(aid: str, text: str) -> str:
    if aid not in avatars.ORDER:
        return ""
    g = avatars.get(aid)["google"]
    seeds = list(g.get("phrase") or []) + list(g.get("exact") or [])
    if not seeds:
        return ""
    about = _cw(text)
    return max(seeds, key=lambda s: (len(_cw(s) & about), -seeds.index(s)))


def _spoke(keyword: str, video: str, source: str, evidence: dict | None = None) -> dict:
    v = textrules.sentence_case(textrules.strip_dashes(" ".join(str(video or "").split())))
    return {"keyword": " ".join(str(keyword or "").lower().split()), "video": v, "post": v,
            "question": v if v.endswith("?") else "", "source": source, "evidence": evidence or {},
            "status": "missing", "url": "", "slug": ""}


def _bank_for(aid: str) -> list[dict]:
    return [content.BY_ID[t] for t in content.ORDER if videoblog.BANK_AVATAR.get(t) == aid]


def _search_spokes(aid: str, rows: list[dict], profile: dict) -> list[dict]:
    brand = str(((profile or {}).get("business") or {}).get("name") or "").lower()
    by: dict[str, dict] = {}
    for r in rows or []:
        q = " ".join(str(r.get("query") or "").lower().split())
        if not q or (brand and brand in q):
            continue
        got = avatars.avatar_of_words(q) or ""
        mine = got == aid if aid in avatars.ORDER else got not in avatars.ORDER
        if not mine:
            continue
        d = by.setdefault(q, {"impressions": 0.0, "clicks": 0.0, "_pos": 0.0, "_w": 0.0})
        imps = float(r.get("impressions") or 0)
        d["impressions"] += imps
        d["clicks"] += float(r.get("clicks") or 0)
        d["_pos"] += float(r.get("position") or 0) * max(imps, 1.0)
        d["_w"] += max(imps, 1.0)
    out = []
    for q, d in sorted(by.items(), key=lambda kv: -kv[1]["impressions"])[:3]:
        ev = {"impressions": int(d["impressions"]), "clicks": int(d["clicks"]),
              "position": round(d["_pos"] / d["_w"], 1) if d["_w"] else 0.0}
        out.append(_spoke(q, q[:1].upper() + q[1:], "search", ev))
    return out


def _mine(aid: str, cluster: str) -> bool:
    return cluster == aid if aid in avatars.ORDER else cluster not in avatars.ORDER


def _map_title(keyword: str, profile: dict) -> str:
    """A video and post title from a map search: 'how long does it take to sell a house knoxville' reads 'How long
    does it take to sell a house in Knoxville?'."""
    raw, place = content.split_place(keyword, profile or {})
    t = ("%s in %s" % (raw, place)) if place and raw else (raw or keyword)
    t = textrules.sentence_case(" ".join(t.split()))
    first = t.split()[0].lower() if t.split() else ""
    return t + "?" if first in ("how", "what", "when", "where", "why", "who", "which", "can", "do", "does", "is",
                                "are", "should", "will") and not t.endswith("?") else t


def _map_spokes(aid: str, rows: list[dict], profile: dict) -> list[dict]:
    """A cluster's spokes from the keyword map: the main searches of its missing and weak question pages, best
    priority first (no priority after the numbered ones), each keyed on its main keyword."""
    mine = [r for r in rows or [] if r.get("main") and r.get("status") in ("missing", "weak")
            and r.get("page_type") == "post" and _mine(aid, str(r.get("cluster") or ""))]
    out = []
    for r in sorted(mine, key=content._map_key):
        ev = {k: r.get(k) for k in ("volume", "volume_scope", "priority", "difficulty", "status", "target_url",
                                    "position") if r.get(k) not in (None, "")}
        s = _spoke(r["keyword"], _map_title(r["keyword"], profile), "map", ev)
        if r.get("status") == "weak":
            s["status"], s["url"] = "weak", str(r.get("target_url") or "")
        out.append(s)
    return out


def _gap_spokes(aid: str, gaps: list[dict]) -> list[dict]:
    """Questions AI answers leave the business out of, for this cluster, labelled so."""
    out = []
    for g in gaps or []:
        q = " ".join(str((g or {}).get("question") or "").split())
        if not q or not _mine(aid, str(g.get("avatar") or "")):
            continue
        s = _spoke(q, q, "gap", {"engines": list(g.get("engines") or [])})
        s["label"] = content.GAP_LABEL
        out.append(s)
    return out


def _dedupe(spokes: list[dict], uniq: list[dict] | None = None) -> list[dict]:
    uniq = list(uniq or [])
    for s in spokes:
        mine = _cw(s["keyword"] + " " + s["video"])
        if any(s["video"].lower() == u["video"].lower() or _jaccard(mine, _cw(u["keyword"] + " " + u["video"])) >= 0.7
               for u in uniq):
            continue
        uniq.append(s)
    return uniq


def _match(spoke: dict, have: list[dict], aid: str, drop=frozenset()) -> dict | None:
    want = _cw(spoke["keyword"] + " " + spoke["video"]) - set(drop)
    best, score = None, 0.0
    for r in have or []:
        if r.get("avatar") not in (aid, None, ""):
            continue
        if r.get("keyword") and r.get("keyword") == spoke["keyword"]:
            return r
        got = _cw(" ".join([str(r.get("keyword") or ""), str(r.get("title") or "")] + list(r.get("topics") or []))) - set(drop)
        sc = _jaccard(want, got)
        if sc > score:
            best, score = r, sc
    return best if score >= 0.4 else None


def clusters(profile: dict, have=None, *, sizing: dict | None = None, gsc_rows: list[dict] | None = None,
             keyword_map: list[dict] | None = None, content_gaps: list[dict] | None = None) -> list[dict]:
    """One cluster per seller avatar in ranked order (the seller seed's shares when given, else the default launch
    order), then the general cluster: {"avatar", "name", "rank", "pillar", "spokes"}. have is the business's posts
    (videoblog.records(): drafts and published); None reads them from the inbound data dir.

    keyword_map (inbound/fanout.load_map rows) and content_gaps (fanout.content_gaps): when either is given, a
    cluster's spokes to make come first from the map's missing and weak question pages in priority order (the main
    keyword as the spoke's keyword) and the questions AI answers leave the business out of (labelled so), then the
    usual sources fill what is left, still at most SPOKES_MAX; the posts the business already wrote stay in the
    cluster for the link map. The pillar keyword is the map's main search for the cluster's situation page (the
    service page for the general cluster). With neither, the plan is what it was before."""
    profile = profile or {}
    have = videoblog.records() if have is None else list(have)
    pl = content.places_of(profile)
    drop = _place_words(profile)
    km = [r for r in keyword_map or [] if isinstance(r, dict)]
    blend = bool(km or content_gaps)
    out = []
    order = avatars.ranked(sizing) + [avatars.GENERAL]
    for rank, aid in enumerate(order, 1):
        place = _place_for(profile, aid)
        spokes: list[dict] = list(_search_spokes(aid, gsc_rows or [], profile))
        if aid in avatars.ORDER:
            card = avatars.get(aid)
            for title in card.get("content") or []:
                seed = _best_seed(aid, title)
                spokes.append(_spoke("%s %s" % (seed, place.lower()) if seed else title, "%s in %s" % (title, place)
                                     if place.lower() not in title.lower() else title, "avatar"))
        for t in _bank_for(aid):
            v = {"place": place, "county": place, "state": pl["state"], "state_name": pl["state_name"]}
            title = content._fill(t["page_h1"], v) if "{place}" in t["page_h1"] else ytmeta.titles(
                t["subject"], place, pl["state"])[1]
            seed = _best_seed(aid, " ".join([t["subject"]] + list(t.get("keywords") or [])))
            kw = ("%s %s" % (seed, place.lower())) if seed else ("%s in %s" % (t["subject"].lower(), place.lower()))
            spokes.append(_spoke(kw, title, "bank"))
        if aid in avatars.ORDER:
            g = avatars.get(aid)["google"]
            for seed in list(g.get("exact") or [])[:4]:
                spokes.append(_spoke("%s %s" % (seed, place.lower()), "%s in %s" % (seed[:1].upper() + seed[1:], place),
                                     "seed"))
        uniq = _dedupe(spokes)
        if blend:
            # The map's missing and weak question pages and the AI answer gaps come first; the usual sources fill
            # what is left; posts already written stay (outside the cap) so the link map keeps them.
            for s in uniq:
                _mark(s, have, aid, drop)
            written = [s for s in uniq if s["status"] in ("have", "draft")]
            to_make = _dedupe(_map_spokes(aid, km, profile) + _gap_spokes(aid, content_gaps or []))
            to_make = _dedupe([s for s in uniq if s["status"] == "missing"], to_make)[:SPOKES_MAX]
            for s in to_make:
                if s["source"] in ("map", "gap") and s["status"] == "missing":
                    _mark(s, have, aid, drop)
            uniq = to_make + _dedupe(written, to_make)[len(to_make):]
        else:
            uniq = uniq[:SPOKES_MAX]
            for s in uniq:
                _mark(s, have, aid, drop)
        purl, own = videoblog.pillar_url(profile, aid)
        if aid in avatars.ORDER:
            seed = (avatars.get(aid)["google"].get("phrase") or [""])[0]
            ptitle = avatars.landing(aid, profile, area=place)["headline"]
        else:
            seed = "we buy houses"
            ptitle = avatars.landing(aid, profile, area=place)["headline"]
            own = own or bool(purl)
        pillar = {"keyword": ("%s %s" % (seed, place.lower())).strip(), "url": purl, "title": ptitle,
                  "status": "have" if own else ("stand-in" if purl else "missing")}
        main = next((r for r in sorted(km, key=content._map_key) if r.get("main") and
                     r.get("page_type") == ("situation" if aid in avatars.ORDER else "service") and
                     _mine(aid, str(r.get("cluster") or ""))), None)
        if main:
            pillar["keyword"] = str(main["keyword"])
            pillar["map_status"] = main.get("status")
            # A situation page the keyword map found on the site is the pillar until the owner names another
            # (content.pillars); before, a site with its own inherited page read "the landing variant stands in".
            if pillar["status"] != "have" and main.get("status") in ("have", "weak", "conflict") and \
                    main.get("target_url"):
                pillar.update(url=str(main["target_url"]), status="have", source="keyword map")
        for s in uniq:
            if s["status"] in ("missing", "weak"):
                s.update(spoke_action(s))
        out.append({"avatar": aid, "name": avatars.name_of(aid), "rank": rank, "place": place, "pillar": pillar,
                    "spokes": uniq, "counts": {k: sum(1 for s in uniq if s["status"] == k)
                                               for k in ("have", "draft", "missing", "weak")}})
    return out


def spoke_action(s: dict) -> dict:
    """When a spoke to make is done and the number to watch, with today's value (COMMON_R4 rule 2)."""
    ev = s.get("evidence") or {}
    kw = s.get("keyword") or ""
    if s.get("status") == "weak":
        at = ev.get("position")
        return {"done_when": "the video is on %s and the page ranks at 10 or better for '%s'" % (
                    s.get("url") or "its page", kw),
                "watch": "its position for '%s', today %s" % (kw, at if at is not None else "no data")}
    if s.get("source") == "search" and ev.get("position") is not None:
        return {"done_when": "the post is published and ranks at 10 or better for '%s'" % kw,
                "watch": "the search's position, today %s on %s impressions" % (ev.get("position"),
                                                                               ev.get("impressions", 0))}
    return {"done_when": "the video is up and its post is published (tell Remy the live link)",
            "watch": "the post's Search Console impressions for '%s', today: no post yet" % kw}


def site_posts(pages, profile: dict | None = None) -> list[dict]:
    """The site's own posts, read from its last crawl, in the shape of a post record (published, with its address
    and title) so the plan counts what the site already has (live 2026-12-08: a site with 16 posts read "0 have" in
    every cluster, because only the posts this team wrote were counted)."""
    from . import onpage
    out, seen = [], set()
    for pg in pages or []:
        if not isinstance(pg, dict) or not pg.get("url") or pg.get("noindex") or pg.get("noindex_header"):
            continue
        try:
            status = int(pg.get("status") or 0)
        except (TypeError, ValueError):
            status = 0
        if not 0 < status < 400 or onpage.page_type(pg, profile) != "post":
            continue
        key = str(pg["url"]).split("#")[0].rstrip("/").lower()
        if key in seen:
            continue
        seen.add(key)
        title = onpage.title_of(pg)
        lead = ([s for s in onpage.SEP_RX.split(title) if s.strip()] or [title])[0].strip()
        # No kind: a post the team writes and marks published ranks first for a link push; these are the fallback.
        # Its seller situation from its own words, else the general group: a "sell fast" post never stands in for
        # an inherited-house spoke.
        aid = avatars.avatar_of_words(" ".join([lead or title] + list(onpage.h1s_of(pg)[:1]))) or avatars.GENERAL
        out.append({"status": "published", "url": str(pg["url"]), "title": lead or title, "keyword": "",
                    "avatar": aid, "kind": "", "source": "site"})
    return out


def _mark(s: dict, have: list[dict], aid: str, drop=frozenset()) -> None:
    """Sets a spoke's status from the business's own posts (have when published, draft otherwise); a spoke no post
    covers keeps its status (missing, or weak from the map)."""
    r = _match(s, have, aid, drop)
    if r:
        s["status"] = "have" if r.get("status") == "published" and str(r.get("url") or "").startswith("http") \
            else "draft"
        s["url"] = r.get("url") or r.get("planned_url") or ""
        s["slug"] = r.get("slug") or ""


def gaps(cls: list[dict]) -> list[dict]:
    """The missing spokes, the top-ranked avatar first and, inside it, the searches the site already shows up for."""
    out = []
    for c in cls or []:
        for i, s in enumerate(c["spokes"]):
            if s["status"] == "missing":
                out.append(dict(s, avatar=c["avatar"], name=c["name"], rank=c["rank"], order=i))
    return sorted(out, key=lambda g: (g["rank"], 0 if g["source"] == "search" else 1, g["order"]))


def refresh_due(items: list[dict], gsc_rows: list[dict] | None = None, *, today: date | None = None) -> list[dict]:
    """Published posts due a refresh: one sitting on page two for a real search, one over a year old, and a winner
    (the most clicks) older than 90 days. Each with why."""
    today = today or date.today()
    pages: dict[str, dict] = {}
    for r in gsc_rows or []:
        u = str(r.get("page") or "").strip()
        if not u:
            continue
        d = pages.setdefault(u.rstrip("/"), {"clicks": 0.0, "best": None})
        d["clicks"] += float(r.get("clicks") or 0)
        pos, imps = float(r.get("position") or 0), float(r.get("impressions") or 0)
        if PAGE_TWO[0] <= pos <= PAGE_TWO[1] and imps >= MIN_IMPRESSIONS:
            if d["best"] is None or imps > d["best"][1]:
                d["best"] = (str(r.get("query") or ""), imps, pos)
    out = []
    top = max((d["clicks"] for d in pages.values()), default=0.0)
    for a in items or []:
        url = str(a.get("url") or "")
        if not url.startswith("http"):
            continue
        try:
            age = (today - datetime.strptime(str(a.get("published") or "")[:10], "%Y-%m-%d").date()).days
        except ValueError:
            age = None
        d = pages.get(url.rstrip("/")) or {}
        why = []
        if d.get("best"):
            q, imps, pos = d["best"]
            why.append("it sits at position %.0f for '%s' (%d impressions): add what the searcher still needs and "
                       "refresh the date" % (pos, q, imps))
        if age is not None and age >= REFRESH_DAYS:
            why.append("it is over a year old: check every fact and the video, and say when it was updated")
        elif age is not None and age >= FRESH_DAYS and top and d.get("clicks") == top:
            why.append("it brings the most clicks: keep it current so it holds its place")
        if why:
            out.append({"url": url, "title": a.get("title") or url, "why": "; ".join(why)})
    return out


def link_map(cls: list[dict]) -> list[dict]:
    """The internal links each cluster needs: the pillar to every spoke, and every spoke to its pillar and two
    siblings (published ones first). {"from", "from_kind", "to", "to_kind", "anchor", "why"}."""
    out = []
    for c in cls or []:
        p = c["pillar"]
        written = [s for s in c["spokes"] if s["status"] in ("have", "draft")]
        written.sort(key=lambda s: 0 if s["status"] == "have" else 1)
        for s in written:
            target = s["url"] or "(the %s post)" % s["keyword"]
            out.append({"from": p["url"] or "(the %s pillar page)" % c["name"].lower(), "from_kind": "pillar",
                        "to": target, "to_kind": "spoke", "anchor": s["video"][:1].lower() + s["video"][1:],
                        "why": "the pillar links to every post in its cluster"})
            out.append({"from": target, "from_kind": "spoke", "to": p["url"] or "(the pillar page)",
                        "to_kind": "pillar", "anchor": p["title"].split(",")[0],
                        "why": "every post links to its pillar"})
            for sib in [x for x in written if x is not s][:2]:
                out.append({"from": target, "from_kind": "spoke", "to": sib["url"] or "(the %s post)" % sib["keyword"],
                            "to_kind": "spoke", "anchor": sib["video"][:1].lower() + sib["video"][1:],
                            "why": "every post links to two siblings"})
    return out


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def plan_90(profile: dict, have=None, pace: int = 1, *, start: date | None = None, clusters_: list[dict] | None = None,
            clusters: list[dict] | None = None, assets: list[dict] | None = None, gsc_rows: list[dict] | None = None,
            sizing: dict | None = None, today: date | None = None) -> dict:
    """The next 13 weeks: pace videos a week from the gaps (one round across the ranked avatars at a time), each
    one's post the same week (video_blog), its Business Profile post and Shorts; a link push in the first week of
    each month for the best published post; a refresh of the top posts in the first week of each quarter (the last
    week when no quarter starts inside the 13)."""
    today = today or date.today()
    start = _monday(start or (today + timedelta(days=(7 - today.weekday()) % 7 or 7)))
    have = videoblog.records() if have is None else list(have)
    cls = clusters or clusters_ or globals()["clusters"](profile, have, sizing=sizing, gsc_rows=gsc_rows)
    pace = max(1, min(int(pace or 1), 3))
    queue: list[dict] = []
    # Missing spokes first; a spoke the keyword map calls weak (its page ranks past 10 or its title lacks the search)
    # is filmed after them, and its video goes on that page.
    per = [[dict(s, avatar=c["avatar"], name=c["name"]) for s in c["spokes"] if s["status"] == "missing"] +
           [dict(s, avatar=c["avatar"], name=c["name"]) for s in c["spokes"] if s["status"] == "weak"] for c in cls]
    while any(per):
        for lst in per:
            if lst:
                queue.append(lst.pop(0))
    # The site's own posts (seoplan.site_posts) count as written, but the link push and the refresh wait for a post
    # the team marks published: a crawl says nothing about which old post is worth a link or how old it is.
    published = assets if assets is not None else [
        {"url": r.get("url"), "title": r.get("title"), "kind": r.get("kind"), "published": r.get("published"),
         "topics": r.get("topics") or [], "avatar": r.get("avatar")}
        for r in have if r.get("status") == "published" and str(r.get("url") or "").startswith("http")
        and r.get("source") != "site"]
    best = videoblog.best_asset(published)
    due = refresh_due(published, gsc_rows, today=today)
    weeks = []
    for i in range(13):
        d = start + timedelta(days=7 * i)
        vids = [queue.pop(0) for _ in range(pace) if queue]
        w = {"week": i + 1, "starts": d.isoformat(), "starts_text": "%s %s %d" % (d.strftime("%a"), d.strftime("%b"), d.day),
             "videos": [{"avatar": v["avatar"], "name": v["name"], "keyword": v["keyword"], "video": v["video"]}
                        for v in vids],
             "post": "the same week (video_blog)", "gbp_post": "one Business Profile post pointing to the post",
             "shorts": "the Shorts cut from the video (cut_plan)"}
        w["video"] = w["videos"][0]["video"] if w["videos"] else "a refresh week: no gap left to film"
        if d.day <= 7:
            w["link_push"] = {"asset": best["title"] if best else "the best post published by then",
                              "url": best["url"] if best else "", "workflow": "link_outreach"}
        if d.day <= 7 and d.month in (1, 4, 7, 10):
            w["refresh"] = {"posts": due[:3], "why": "the first week of the quarter: refresh the top posts"}
        weeks.append(w)
    if not any(w.get("refresh") for w in weeks):
        weeks[-1]["refresh"] = {"posts": due[:3], "why": "no quarter starts inside these weeks: refresh the top posts "
                                                         "in the last one"}
    notes = []
    if not best:
        notes.append("No post is marked published yet, so the link pushes wait for the first one (tell Remy the live "
                     "link with published_url).")
    if not queue and sum(len(w["videos"]) for w in weeks) < 13 * pace:
        notes.append("The clusters run out of gaps inside the 90 days; the spare weeks refresh older posts.")
    return {"start": start.isoformat(), "pace": pace, "weeks": weeks, "notes": notes, "refresh_due": due,
            "best_asset": best}


def markdown(profile: dict, cls: list[dict], plan: dict | None = None, *, basis: str = "") -> str:
    name = str(((profile or {}).get("business") or {}).get("name") or "the business")
    out = ["# SEO content plan for %s" % name, ""]
    if basis:
        out += ["Avatar order: %s." % basis, ""]
    for c in cls:
        p = c["pillar"]
        out += ["## %s" % c["name"], "",
                "Pillar page: %s (%s), keyword '%s'%s." % (p["title"], p["url"] or "no site set", p["keyword"],
                                                         "" if p["status"] == "have" else
                                                         ", the landing variant stands in until the page exists"
                                                         if p["status"] == "stand-in" else ", missing"), "",
                "| Status | Keyword | Video and post | Done when (the number to watch) |", "| --- | --- | --- | --- |"]
        for s in c["spokes"]:
            ev = s.get("evidence") or {}
            extra = (" (Search Console: %d impressions, position %s)" % (ev.get("impressions", 0), ev.get("position"))
                     if s["source"] == "search" else "")
            if s["source"] == "map":
                vol = ev.get("volume")
                extra = " (keyword map: %s%s)" % (
                    ("%s searches a month, %s" % (vol, ev.get("volume_scope"))) if vol is not None else "no volume data",
                    ("; its page is weak: %s" % s["url"]) if s["status"] == "weak" and s.get("url") else "")
            elif s["source"] == "gap":
                extra = " (%s%s)" % (content.GAP_LABEL, ("; %s" % ", ".join(ev.get("engines") or []))
                                     if ev.get("engines") else "")
            done = ("%s (%s)" % (s["done_when"], s["watch"])) if s.get("done_when") else ""
            out.append("| %s | %s | %s%s | %s |" % (s["status"], s["keyword"], s["video"], extra, done))
        out.append("")
    if plan:
        out += ["## The next 90 days", "", "| Week | Starts | Video | Also |", "| --- | --- | --- | --- |"]
        for w in plan["weeks"]:
            also = ["post the same week"]
            if w.get("link_push"):
                also.append("link push for %s" % w["link_push"]["asset"])
            if w.get("refresh"):
                also.append("refresh %d post%s" % (len(w["refresh"]["posts"]), "" if len(w["refresh"]["posts"]) == 1
                                                   else "s") if w["refresh"]["posts"] else "refresh the top posts")
            out.append("| %d | %s | %s | %s |" % (w["week"], w["starts_text"], w["video"], "; ".join(also)))
        for n in plan.get("notes") or []:
            out += ["", n]
        if plan.get("refresh_due"):
            out += ["", "## Due a refresh", ""] + ["- %s: %s" % (d["title"], d["why"]) for d in plan["refresh_due"]]
        out.append("")
    lm = link_map(cls)
    if lm:
        out += ["## Internal links to add", ""] + ["- From %s to %s, anchor '%s' (%s)" % (x["from"], x["to"], x["anchor"],
                                                                                     x["why"]) for x in lm[:40]]
        out.append("")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).rstrip() + "\n"


def rows(cls: list[dict]) -> list[dict]:
    """One CSV row a spoke (and one a pillar)."""
    out = []
    for c in cls:
        p = c["pillar"]
        out.append({"rank": c["rank"], "avatar": c["avatar"], "kind": "pillar", "status": p["status"],
                    "keyword": p["keyword"], "title": p["title"], "url": p["url"], "source": "avatar"})
        for s in c["spokes"]:
            out.append({"rank": c["rank"], "avatar": c["avatar"], "kind": "spoke", "status": s["status"],
                        "keyword": s["keyword"], "title": s["video"], "url": s["url"], "source": s["source"]})
    return out
