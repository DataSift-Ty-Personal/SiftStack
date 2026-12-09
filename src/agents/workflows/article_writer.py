"""article_writer: a full article written by a model, checked in code and staged for a person (Remy's workflow,
team/roster.yaml; round 5, 2026-12-08).

Two kinds (inbound/articles.py does the work):
  a blog post for the business's own site. Ask with a topic, or with none and the topic comes first found from: a
    question AI answers leave the business out of, the keyword map's missing or weak post pages (highest priority
    first), the SEO plan's next spoke and the content calendar's week, then a seller avatar's topic nobody has
    written yet. A topic an existing post covers is passed over (an asked one is refused) with the post to improve.
  a contributor article for another site that said yes to a contributor pitch: ask "write the contributor article for
    <site>", with the site's guidelines pasted. No link, no pitch, no price in it; the author line is the business's
    name and site only (Google's link spam policy).

Money: the model writes inside the inbound team's day cap (INBOUND_DAILY_USD) and the article's own cap
(INBOUND_ARTICLE_MAX_USD, default $0.50). The research before it (DataForSEO's results page with its People Also Ask
questions, else SerpApi) is paid only on a live box, a free one where a live stage queued the task, or with
INBOUND_SPEND_WHEN_DRY=1; otherwise the article is written from the keyword map, the brief and the avatar notes alone
and the answer says what was not researched. Reading pages (the site's own, the top results, the sources) is free,
with robots.txt obeyed.

Nothing is published or sent. The article is staged as an `article` batch for a named person to release; in the
profile's `astro` format the release copies the post into blog.repo_path's src/content/blog (never git). In the
`wordpress` format a blog_draft batch is staged instead (released on a live box only).
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, timedelta
from pathlib import Path

from .. import config, slack, store

NAME = "article_writer"
DFS = None          # tests: a DataForSEO-shaped client, or callable(allow) -> client; None builds the real one
SERP = None         # tests: a SerpApi-shaped client; None builds one with the inbound caps
FETCH = None        # tests: (url) -> a page shaped like siteaudit.fetch_page; None reads the page
PAGES = None        # tests: (profile) -> the site's crawled pages; None reads the kept crawl or crawls
SITEMAP = None      # tests: (site) -> the sitemap's page URLs; None reads them
CRAWL_FRESH_DAYS = 7
PAA_CLICKS = 2
SOURCE_PAGES = 2


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task.get("id") or 0)))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def may_spend(task: dict) -> bool:
    return config.task_live(task) or (os.environ.get("INBOUND_SPEND_WHEN_DRY") or "").strip().lower() in (
        "1", "true", "yes", "on")


def _dfs(allow: bool, cap: float):
    from inbound import dataforseo, spendcap
    if DFS is not None:
        return DFS(allow) if callable(DFS) else (DFS if allow else None)
    if not allow or not dataforseo.ready():
        return None
    hooks = dict(zip(("on_call", "on_cost"), spendcap.dataforseo_hooks(NAME)))
    return dataforseo.client(max_usd=cap, **hooks)


def _serp(allow: bool):
    from inbound import articles, history, spendcap
    from inbound import serp as serp_mod
    if not allow:
        return None
    if SERP is not None:
        SERP.on_search = spendcap.searcher(NAME, articles.MAX_SEARCHES)
        return SERP
    client = serp_mod.SerpApi(cache_dir=history.files_dir("serp_cache"), cache_hours=72,
                              on_search=spendcap.searcher(NAME, articles.MAX_SEARCHES))
    return client if client.ready() else None


def _fetch(url: str) -> dict:
    from inbound import siteaudit
    if FETCH is not None:
        return FETCH(url) or {}
    return siteaudit.fetch_page(url, timeout=20)


# ---------------------------------------------------------------------- the site and what was written before
def site_read(p: dict, today: date | None = None, *, crawl: bool = True) -> tuple[list[dict], list[dict], str]:
    """(the site's crawled pages, its posts and the articles already written, a note). The SEO stages' kept crawl is
    read when it is this week's; else the site is crawled (free GETs, robots.txt obeyed) unless crawl is False (the
    stage's plan, which reads only the kept crawl and the sitemap)."""
    from inbound import articles, videoblog
    from ..autopilot import inbound_seo as seo
    site = str(((p.get("business") or {}).get("site")) or "").strip()
    note = ""
    if PAGES is not None:
        pages = list(PAGES(p) or [])
    else:
        pages = []
        last = seo.last_crawl(site) if site else None
        day = str((last or {}).get("day") or "")[:10]
        fresh = False
        if last and last.get("pages") and day:
            try:
                fresh = today is not None and (today - date.fromisoformat(day)).days <= CRAWL_FRESH_DAYS
            except ValueError:
                fresh = False
        if fresh or (last and last.get("pages") and not crawl):
            pages = list(last["pages"])
            note = "read the site's crawl from %s (%d pages)" % (day, len(pages))
        elif site and crawl:
            try:
                from inbound import siteaudit
                delay = float(seo.CRAWL_DELAY) if seo.CRAWL_DELAY is not None else 0.6
                got = siteaudit.crawl(site, max_pages=80, delay_s=delay, session=seo.http(), profile=p)
                pages = got.get("pages") or []
                if pages and today is not None:
                    seo.save_crawl(got, site, today.isoformat())
                note = "read %d pages of the site" % len(pages)
            except Exception as exc:  # noqa: BLE001  (no site: the drafts and the record still hold the article)
                note = "the site could not be read (%s)" % str(exc)[:100]
        elif not site:
            note = "business.site is not set, so the site's posts were not read"
        else:
            note = "the site has not been crawled yet, so only its sitemap was read"
    urls: list[str] = []
    if site:
        try:
            urls = list(SITEMAP(site) or []) if SITEMAP is not None else articles.sitemap_urls(site, http=seo.http())
        except Exception:  # noqa: BLE001  (no sitemap: the crawl alone)
            urls = []
    posts = articles.posts_from(pages, urls, videoblog.records(), earlier_articles())
    return pages, posts, note


def earlier_articles() -> list[dict]:
    from inbound import history
    out: list[dict] = []
    for status in ("draft", "needs_person", "released"):
        out += history.drafts("article", status=status, limit=80)
    return out


def given_facts(details: str) -> list[str]:
    return [m.group(1).strip() for m in re.finditer(r"(?im)^\s*(?:local\s+)?facts?\s*:\s*(.{6,400})$", str(details or ""))]


def owner_story(p: dict, details: str = "") -> str:
    from . import page_draft
    return page_draft.owner_story(p, details)


def plan_inputs(p: dict, today: date | None = None) -> dict:
    """The topic sources the pick reads, all free: the content gaps, the keyword map, the SEO plan's missing spokes and
    the content calendar's week."""
    from inbound import seoplan, videoblog
    from ..autopilot import inbound_content as ic
    kmap, gaps = ic.keyword_map_rows(), ic.content_gap_rows()
    plan_gaps: list[dict] = []
    try:
        cls = seoplan.clusters(p, videoblog.records(), keyword_map=kmap, content_gaps=gaps)
        plan_gaps = seoplan.gaps(cls)
    except Exception:  # noqa: BLE001  (no plan: the other sources still pick)
        plan_gaps = []
    today = today or ic.business_today()
    monday = today + timedelta(days=(7 - today.weekday()) % 7 or 7)
    week = None
    for start in (monday - timedelta(days=7), monday):
        week = ic.planned_week(start) or week
    return {"keyword_map": kmap, "content_gaps": gaps, "plan_gaps": plan_gaps, "calendar_week": week}


def next_topic(p: dict, *, ask: str = "", today: date | None = None, crawl: bool = True) -> dict:
    """The pick (inbound/articles.pick_topic) with the site read and the topic sources, plus the pages and posts."""
    from inbound import articles
    pages, posts, note = site_read(p, today, crawl=crawl)
    src = plan_inputs(p, today)
    pick = articles.pick_topic(p, ask=ask, posts=posts, **src)
    return dict(pick, pages=pages, posts=posts, site_note=note, keyword_map=src["keyword_map"])


def estimate(research: bool) -> tuple[float, float]:
    """(about what an article costs, the most it may cost): the first call and its one retry at a typical length (all
    seven real runs on a live business profile, 2026-12-08, took the retry and cost $0.087 to $0.101 each), or two full calls
    at the most, plus the research."""
    from inbound import articles
    typical = 2 * articles.call_cost(5500, 2600) + (0.015 if research else 0.0)
    most = 2 * articles.call_cost(6000, articles.MAX_TOKENS) + (articles.RESEARCH_USD if research else 0.0)
    return round(typical, 3), round(min(most, articles.run_cap()), 3)


# ---------------------------------------------------------------------- a contributor article's pitch and guidelines
def pitch_for(host: str) -> dict:
    """The link outreach item that pitched this site (its idea, the editor's name, the page), newest first; {} when
    no outreach batch holds the site."""
    from ..autopilot import ledger
    try:
        rows = sorted(ledger.batches(), key=lambda r: -int(r["id"]))
    except Exception:  # noqa: BLE001
        return {}
    for row in rows:
        if row.get("kind") != "link_outreach":
            continue
        b = ledger.batch(int(row["id"])) or {}
        for it in b.get("items") or []:
            dom = str(it.get("domain") or "").lower().removeprefix("www.")
            if dom and (dom == host or host.endswith("." + dom) or dom.endswith("." + host)):
                return it
    return {}


def _idea(text: str) -> tuple[str, str]:
    """(the article idea, a fact the pitch offered from the business's own work)."""
    t = " ".join(str(text or "").split())
    m = re.search(r"\.\s*From our own work:\s*(.+)$", t, re.I)
    fact = m.group(1).strip() if m else ""
    idea = t[:m.start()] if m else t
    idea = re.sub(r'^a plain answer to "(.+)"$', r"\1", idea.rstrip(". ")).strip()
    return idea, fact


# ---------------------------------------------------------------------- the whole job, shared with the weekly stage
def produce(p: dict, *, task: dict, kind: str = "blog", topic_text: str = "", host: str = "", guidelines: str = "",
            details: str = "", allow: bool = False, fmt: str = "", accepted: dict | None = None,
            folder: Path | None = None, today: date | None = None, book: bool = True, pick: dict | None = None,
            topic: dict | None = None, cap: float | None = None) -> dict:
    """Pick (or take) the topic, research when allowed, write, check, write the files, keep the drafts and stage the
    article for a named person. The result carries everything the Slack answer and the stage say. The stage passes
    the pick it already made (next_topic) and the topic it chose from it; cap is the article's own cap (default
    INBOUND_ARTICLE_MAX_USD, $0.50), research and model together."""
    from inbound import articles, brief, history, spendcap, videoblog
    from ..autopilot import inbound_blog, inbound_articles
    from ..autopilot import inbound_content as ic
    from ..autopilot import inbound_seo as seo
    today = today or ic.business_today()
    folder = folder or _folder(task)
    files = folder / "files"
    files.mkdir(parents=True, exist_ok=True)
    base = {"run_dir": str(folder), "kind": kind, "files": [], "notes": [], "usd": 0.0}
    if not articles.enabled():
        return dict(base, ok=False, problem="drafting is off here (no model key, ANTHROPIC_API_KEY, or INBOUND_DRAFTS=off), "
                                            "so nothing was written")
    accepted_id = None
    pitch: dict = {}
    if kind == "blog":
        pick = pick or next_topic(p, ask=topic_text, today=today)
        pages, posts = pick.get("pages") or [], pick.get("posts") or []
        if pick.get("site_note"):
            base["notes"].append(pick["site_note"])
        topic = topic or pick.get("topic")
        if not topic:
            sk = pick.get("skipped") or []
            if pick.get("covered"):
                why = sk[0]["why"] if sk else "an existing post already covers it"
                return dict(base, ok=False, refused=why, skipped=sk[:5],
                            problem="not written: %s (ask with a narrower question if this is a different angle)" % why)
            return dict(base, ok=False, skipped=sk[:5],
                        problem="nothing to write: every topic the plan holds is covered by a post or an earlier article")
    else:
        pick = {}
        host = articles._host(host)
        if not host:
            return dict(base, ok=False, problem="name the site the article is for, for example: write the contributor "
                                                "article for blog.example.com")
        pages, posts, note = site_read(p, today, crawl=False)
        accepted = accepted or next((d for d in history.drafts("contributor_accepted", limit=100)
                                     if articles._host((d.get("body") or {}).get("site") or d.get("subject")) == host), None)
        accepted_id = (accepted or {}).get("id")
        pitch = pitch_for(host)
        idea, fact = _idea(topic_text or (pitch.get("idea") or ""))
        if not idea:
            return dict(base, ok=False, problem="say what the article is about (the pitch's idea), for example: write the "
                                                "contributor article for %s about selling a parent's house" % host)
        if fact:
            details = (details + "\nFact: " + fact).strip()
        topic = articles._cand(idea, p, source="contributor", why="%s said yes to the pitch" % host, title=idea)
        if not articles._norm(guidelines):
            page = (accepted or {}).get("body", {}).get("url") or pitch.get("page_url") or ""
            if page:
                try:
                    pg = _fetch(page)
                    guidelines = articles._norm(pg.get("body_text") or pg.get("text") or "")[:3000]
                    if guidelines:
                        base["notes"].append("the host's guidelines were read from %s" % page)
                except Exception:  # noqa: BLE001
                    guidelines = ""
    cap = articles.run_cap() if cap is None else max(0.0, float(cap))
    research_cap = min(articles.RESEARCH_USD, cap)
    dfs = _dfs(allow, research_cap)
    serp = _serp(allow)
    extra = list(((p.get("blog") or {}).get("source_domains")) or [])
    res = articles.research(topic, p, dfs=dfs, serp=serp, fetch=_fetch, pages=3, sources=SOURCE_PAGES,
                            paa_clicks=PAA_CLICKS, extra_sources=extra)
    if not allow:
        res["notes"].insert(0, "not researched: this box does not spend on searches (a live box, or "
                               "INBOUND_SPEND_WHEN_DRY=1, reads the results page and its questions first)")
    elif dfs is None and serp is None:
        res["notes"].insert(0, "not researched: neither DataForSEO nor SerpApi is set up here")
    research_usd = float(res.get("usd") or 0.0)
    facts_lines = brief.facts()
    story = owner_story(p, details)
    given = given_facts(details)
    kmap = pick.get("keyword_map") if pick else ic.keyword_map_rows()
    slug_guess = videoblog.slug_of(topic["keyword"])
    landing = videoblog.landing_url(p, topic["avatar"]) if kind == "blog" else ""
    money = articles.money_page(topic, pages, p, cta_url=landing, keyword_map=kmap) if kind == "blog" else None
    cta = videoblog.cta_url(p, topic["avatar"], slug_guess) if kind == "blog" else ""
    post_url = videoblog.post_url(p, slug_guess) if kind == "blog" else ""
    eho = any(re.search(r"equal housing", " ".join([str(pg.get("body_text") or "")] +
                                                   [str(x) for x in pg.get("paragraphs") or []]), re.I)
              for pg in pages or [])
    others = {}
    for po in posts or []:
        if po.get("text"):
            others["%s (%s)" % (po.get("url") or po.get("title") or "a post", po.get("from") or "the site")] = po["text"]
    left = min(cap - research_usd, spendcap.usd_left())
    if left <= 0:
        return dict(base, ok=False, usd=round(research_usd, 5), research=_research_summary(res),
                    problem="the inbound team's spend for today is used (INBOUND_DAILY_USD), so nothing was written")
    out = articles.write(kind, topic, p, res, money=money, cta_url=cta, host=host, guidelines=guidelines, given=given,
                         story=story, facts_lines=facts_lines, others=others, post_url=post_url, eho=eho, cap=left,
                         details=details)
    model_usd = float(out.get("usd") or 0.0)
    if model_usd:
        spendcap.book(model_usd)
    total = round(research_usd + model_usd, 5)
    if book:
        seo.book_task(task, total, "article: model $%.4f, research $%.4f" % (model_usd, research_usd))
    base.update(usd=total, model_usd=round(model_usd, 5), research_usd=round(research_usd, 5),
                research=_research_summary(res), topic=topic, model=out.get("model"), job=out.get("job"))
    if not out.get("ok"):
        return dict(base, ok=False, problem="not written: %s" % (out.get("problem") or "the model returned nothing"))
    art = out["article"]
    chk = out["checks"]
    needs = bool(out["needs_person"])
    if kind == "blog":
        slug = videoblog.free_slug(art["slug"])
        if slug != art["slug"]:
            base["notes"].append("the slug %s is held by another post in the record, so this one is %s" % (art["slug"], slug))
            art["slug"] = slug
        if cta and slug != slug_guess:
            fixed = videoblog.cta_url(p, topic["avatar"], slug)
            art["body"] = art["body"].replace(cta, fixed)
            cta = fixed
        post_url = videoblog.post_url(p, art["slug"])
    result = dict(base, ok=True, needs_person=needs, title=art["title"], slug=art.get("slug") or "",
                  words=chk["stats"].get("words", 0), grade=chk["stats"].get("grade", 0.0),
                  questions=chk["stats"].get("questions", 0), tables=chk["stats"].get("tables", 0),
                  story_slots=chk["stats"].get("story_slots", 0), fact_slots=chk["stats"].get("fact_slots", 0),
                  problems=chk["block"], warnings=chk["warn"], attempts=out["attempts"],
                  first_problems=list(out.get("first_problems") or []),
                  notes=base["notes"] + list(out.get("notes") or []), cited=len(art.get("sources") or []))
    if kind == "blog":
        return _finish_blog(p, task, result, art, topic, pick, res, money, post_url, cta, fmt, files, today)
    return _finish_contributor(p, task, result, art, topic, host, guidelines, accepted_id, pitch, files)


def _research_summary(res: dict) -> dict:
    return {"used": res.get("used"), "pages_from": res.get("pages_from") or "",
            "paa": [q.get("question") for q in res.get("paa") or []][:8],
            "rivals": [r.get("url") for r in res.get("rivals") or []],
            "hidden": ["%s (%s)" % (h.get("title") or "untitled", h.get("domain") or "?") for h in res.get("hidden") or []][:5],
            "sources": [s.get("url") for s in res.get("sources") or []],
            "notes": list(res.get("notes") or [])[:4], "searches": res.get("searches", 0), "usd": res.get("usd", 0.0)}


def _check_file(files: Path, art: dict, result: dict, extra: dict) -> str:
    name = "article_check.json"
    body = {"title": art.get("title"), "meta": art.get("meta"), "slug": art.get("slug"), "needs_person": result["needs_person"],
            "problems": result["problems"], "warnings": result["warnings"], "notes": result["notes"],
            "words": result["words"], "grade": result["grade"], "research": result.get("research"),
            "model": result.get("model"), "job": result.get("job"), "usd": result["usd"]}
    body.update(extra)
    (files / name).write_bytes(json.dumps(body, indent=1, default=str).encode("utf-8"))
    return name


def _pack(lines: list[str]) -> bytes:
    from inbound import textrules
    return (textrules.strip_dashes("\n".join(lines)).rstrip() + "\n").encode("utf-8")


def _finish_blog(p, task, result, art, topic, pick, res, money, post_url, cta, fmt, files, today) -> dict:
    from inbound import articles, history, videoblog
    from ..autopilot import inbound_blog, inbound_articles
    blog = p.get("blog") or {}
    fmt = (fmt or str(blog.get("format") or articles.DEFAULT_FORMAT)).strip().lower()
    if fmt not in articles.FORMATS:
        result["notes"].append("blog.format '%s' is not one of %s, so the post is Markdown" % (fmt, ", ".join(articles.FORMATS)))
        fmt = articles.DEFAULT_FORMAT
    slug = art["slug"]
    tags = articles.tags_for(topic, p)
    hero = articles.hero_path(p, slug)
    if fmt == "astro":
        name = "%s.md" % slug
        (files / name).write_bytes(articles.astro_text(art, p, today, tags, hero=hero).encode("utf-8"))
        bad = articles.astro_problems((files / name).read_text(encoding="utf-8"))
        if bad:
            result["problems"] = result["problems"] + ["the post's frontmatter: %s" % "; ".join(bad)]
            result["needs_person"] = True
    elif fmt == "html" or fmt == "wordpress":
        name = "%s.html" % slug
        html_body = articles.html_text(art) if fmt == "html" else (articles.md_to_html(art["body"]) + "\n" +
                                                                   articles.md_to_html(articles._sources_section(art)))
        (files / name).write_bytes(html_body.encode("utf-8"))
    else:
        name = "%s.md" % slug
        (files / name).write_bytes(articles.markdown_text(art).encode("utf-8"))
    to_post = []
    try:
        site_posts = [pg for pg in pick.get("pages") or [] if articles.onpage.POST_PATH.search(articles.onpage.path_of(pg.get("url") or ""))]
        to_post = articles.linkgraph.suggest_links_to(post_url, articles.phrases_to(topic, art["title"], p), site_posts,
                                                      max_links=5) if post_url else []
    except Exception:  # noqa: BLE001  (no suggestions is a short pack, never a failed article)
        to_post = []
    from_links = [(t, u) for t, u in articles.md_links(art["body"]) if money and
                  articles.siteaudit.url_key(u) == articles.siteaudit.url_key(money["url"])]
    pack = ["# Article pack: %s" % art["title"], "",
            "Status: %s" % ("NEEDS A PERSON: %d problem%s below" % (len(result["problems"]), "" if len(result["problems"]) == 1 else "s")
                            if result["needs_person"] else "ready for a person to read and publish"),
            "Main search: %s" % topic["keyword"], "Topic from: %s (%s)" % (topic["source"].replace("_", " "), topic["why"]),
            "Title: %s" % art["title"], "Meta description: %s" % art.get("meta", ""), "Slug: %s" % slug,
            "Planned address: %s" % (post_url or "(no blog address: blog.base_url or business.site)"),
            "Format: %s" % fmt,
            "Words: %s; reading grade %.1f; %d question sections; %d table; %d story slots; %d fact slots" % (
                "{:,}".format(result["words"]), result["grade"], result["questions"], result["tables"],
                result["story_slots"], result["fact_slots"]), ""]
    pack.append("## Before it goes live")
    if result["story_slots"] or result["fact_slots"]:
        pack.append("- Fill every [Story: ...] slot with the owner's real story and every [Fact needed: ...] slot from "
                    "the source it names, or take the sentence out.")
    pack += ["- Problem: %s" % x for x in result["problems"]]
    pack += ["- Check: %s" % x for x in result["warnings"][:8]]
    pack += ["", "## Research", "- Results page: %s" % {"dataforseo": "read through DataForSEO", "serpapi": "read through SerpApi",
                                                         "none": "not read"}.get(res.get("used") or "none", "not read")]
    if res.get("pages_from") and res.get("pages_from") != res.get("used"):
        pack.append("- The top pages' addresses: from one SerpApi search (DataForSEO's results hid them behind Google's "
                    "redirect links)")
    pack += ["- %s" % n for n in res.get("notes") or []][:4]
    if res.get("paa"):
        pack.append("- People Also Ask: %s" % "; ".join(q["question"] for q in res["paa"][:8]))
    if res.get("rivals"):
        pack.append("- Top pages read for their headings only: %s" % "; ".join(r["url"] for r in res["rivals"]))
    if res.get("hidden"):
        pack.append("- Google hid the addresses of these top results behind its own redirect links, so their pages were "
                    "not read (their titles and sites were used): %s" % "; ".join(
                        "%s (%s)" % (h.get("title") or "untitled", h.get("domain") or "?") for h in res["hidden"][:5]))
    if res.get("sources"):
        pack.append("- Source pages given to the model: %s" % "; ".join(s["url"] for s in res["sources"]))
    pack += ["", "## Internal links"]
    if from_links:
        pack.append("- From this post to %s on the words '%s'." % (money["url"], from_links[0][0]))
    elif money:
        pack.append("- From this post: no link to %s yet; add one in a body paragraph." % money["url"])
    pack.append("- The button: %s" % (cta or "(no landing page: blog.landing_url or business.site)"))
    if to_post:
        pack.append("- Links worth adding to this post from existing posts, once it is live:")
        pack += ["  - On %s, link the words '%s' in: %s" % (s["source"], s["anchor"], s["sentence"]) for s in to_post]
    else:
        pack.append("- No existing post says this post's words yet, so there is no link to it to suggest.")
    if fmt == "astro":
        pack += ["", "## Hero image", articles.image_brief(art, topic, hero),
                 "The heroImage path is a placeholder: put the image at public/%s (or delete the heroImage line) before "
                 "committing, or the page shows a missing image." % hero.lstrip("/")]
        pack.append("The release copies the post into %s/src/content/blog/%s.md when blog.repo_path is set, and never "
                    "runs git: read it there, add the image, commit and push." % (blog.get("repo_path") or "<repo_path>", slug))
    if result.get("first_problems"):
        pack += ["", "## The first draft went back once for"] + ["- %s" % x for x in result["first_problems"][:8]]
    pack += ["", "## Cost", "Model: $%.4f (%s, %d call%s); research: $%.4f." % (
        result["model_usd"], result.get("model") or "the drafts model", result["attempts"],
        "" if result["attempts"] == 1 else "s", result["research_usd"])]
    if result.get("job") == articles.FALLBACK_JOB:
        pack.append("The %s model job is not in the registry yet, so the drafts model wrote it." % articles.MODEL_JOB)
    (files / "article_pack.md").write_bytes(_pack(pack))
    check_name = _check_file(files, art, result, {"links_to_post": to_post, "format": fmt})
    result["files"] = [name, "article_pack.md", check_name]
    result["format"] = fmt
    result["post_url"] = post_url
    result["money_url"] = (money or {}).get("url") or ""
    result["links_to_post"] = len(to_post)
    did = history.add_draft("article", art["title"], {
        "kind": "blog", "keyword": topic["keyword"], "slug": slug, "url": post_url, "title": art["title"],
        "text": "\n".join(articles.prose(art["body"])), "format": fmt, "file": str(files / name), "source": topic["source"],
        "needs_person": result["needs_person"], "problems": result["problems"][:8], "task": int(task.get("id") or 0)},
        status="needs_person" if result["needs_person"] else "draft")
    result["draft_id"] = did
    try:
        videoblog.save_draft({"slug": slug, "h1": art["title"], "url": post_url, "keyword": topic["keyword"],
                              "avatar": topic["avatar"], "topics": articles.key_words(topic["keyword"], p),
                              "word_count": result["words"]}, kind="guide")
    except Exception as exc:  # noqa: BLE001  (a record that cannot be kept is said, the article stands)
        result["notes"].append("the post record could not be written (%s)" % str(exc)[:100])
    gid = (topic.get("ref") or {}).get("gap_id")
    if topic["source"] == "content_gap" and gid:
        try:
            history.set_draft(int(gid), "used")
        except (TypeError, ValueError):
            pass
    item_path = files / name
    sha = articles.file_sha(item_path)
    if fmt == "wordpress":
        wp = inbound_blog.wp_settings()
        if wp["ready"]:
            result["batch"] = inbound_blog.stage([{"html_file": str(item_path), "sha256": sha, "title": art["title"],
                                                   "slug": slug, "excerpt": art.get("meta", "")}])
            result["batch_kind"] = "blog_draft"
        else:
            result["batch"] = None
            result["notes"].append("WordPress is not connected (%s), so the HTML file is the deliverable to paste" % wp["why"])
        return result
    result["batch"] = inbound_articles.stage([{
        "kind": "blog", "format": fmt, "file": str(item_path), "sha256": sha, "slug": slug, "title": art["title"],
        "needs_person": result["needs_person"], "problems": result["problems"][:5], "draft_id": did,
        "pack": str(files / "article_pack.md"), "task": int(task.get("id") or 0)}])
    result["batch_kind"] = inbound_articles.KIND
    return result


def _finish_contributor(p, task, result, art, topic, host, guidelines, accepted_id, pitch, files) -> dict:
    from inbound import articles, history
    from ..autopilot import inbound_articles
    stem = re.sub(r"[^a-z0-9]+", "-", host.lower()).strip("-")[:50] or "host"
    name = "article_%s.md" % stem
    (files / name).write_bytes(articles.markdown_text(art, with_sources=False).encode("utf-8"))
    src = articles._sources_section(art)
    names = [name]
    if src:
        (files / ("sources_%s.md" % stem)).write_bytes((src + "\n").encode("utf-8"))
        names.append("sources_%s.md" % stem)
    bio = articles.bio_line(p, guidelines)
    (files / "bio_line.txt").write_bytes(((bio or "(the host's guidelines allow no author line)") + "\n").encode("utf-8"))
    editor = str(pitch.get("name") or "")
    note = articles.cover_note(p, host, art["title"], result["words"], bio, editor)
    reply = articles.reply_draft(p, host, art["title"], editor)
    (files / "cover_note.txt").write_bytes(note.encode("utf-8"))
    (files / "reply_draft.txt").write_bytes(reply.encode("utf-8"))
    names += ["bio_line.txt", "cover_note.txt", "reply_draft.txt"]
    lo, hi, said = articles.guideline_band(guidelines)
    pack = ["# Contributor article pack: %s" % art["title"], "",
            "Status: %s" % ("NEEDS A PERSON: %d problem%s below" % (len(result["problems"]), "" if len(result["problems"]) == 1 else "s")
                            if result["needs_person"] else "ready for a person to read and send"),
            "For: %s%s" % (host, (" (editor: %s)" % editor) if editor else ""),
            "Length: %s words (the host's band: %d to %d%s)" % ("{:,}".format(result["words"]), lo, hi,
                                                                "" if said else ", the default: its guidelines named none"),
            "Reading grade: %.1f" % result["grade"], "",
            "## The rules it was held to",
            "- No link, no anchor text and no pitch in the article, and never a price. Google's link spam policy counts an "
            "article written to place links on another site as link spam, so the only mention of the business is the "
            "author line below, which the host links or not.",
            "- Author line: %s" % (bio or "none (the host's guidelines allow none)"), ""]
    pack.append("## Before it goes out")
    if result["story_slots"] or result["fact_slots"]:
        pack.append("- Fill every [Story: ...] and [Fact needed: ...] slot, or take the sentence out.")
    pack += ["- Problem: %s" % x for x in result["problems"]]
    pack += ["- Check: %s" % x for x in result["warnings"][:8]]
    pack += ["- The reply for the link thread is in reply_draft.txt: paste it into the thread in Instantly's Unibox. "
             "Nothing was sent."]
    if result.get("first_problems"):
        pack += ["", "## The first draft went back once for"] + ["- %s" % x for x in result["first_problems"][:8]]
    pack += ["", "## Cost", "Model: $%.4f; research: $%.4f." % (result["model_usd"], result["research_usd"])]
    (files / "article_pack.md").write_bytes(_pack(pack))
    names.append("article_pack.md")
    names.append(_check_file(files, art, result, {"host": host, "bio": bio}))
    did = history.add_draft("article", art["title"], {
        "kind": "contributor", "keyword": topic["keyword"], "slug": art.get("slug") or "", "url": "", "title": art["title"],
        "site": host, "text": "\n".join(articles.prose(art["body"])), "file": str(files / name),
        "needs_person": result["needs_person"], "problems": result["problems"][:8], "task": int(task.get("id") or 0)},
        status="needs_person" if result["needs_person"] else "draft")
    rid = history.add_draft("link_reply", host, {"site": host, "to": pitch.get("email") or "", "text": reply,
                                                 "article_draft": did, "task": int(task.get("id") or 0)})
    if accepted_id:
        history.set_draft(int(accepted_id), "written")
    result.update(files=names, host=host, bio=bio, draft_id=did, reply_id=rid)
    result["batch"] = inbound_articles.stage([{
        "kind": "contributor", "site": host, "file": str(files / name), "sha256": articles.file_sha(files / name),
        "files": [str(files / n) for n in names], "title": art["title"], "needs_person": result["needs_person"],
        "problems": result["problems"][:5], "draft_id": did, "reply_id": rid, "accepted_id": accepted_id,
        "task": int(task.get("id") or 0)}])
    result["batch_kind"] = inbound_articles.KIND
    return result


# ---------------------------------------------------------------------- the workflow's two ends
def _site_of_ask(inputs: dict, details: str) -> str:
    raw = str(inputs.get("site") or "").strip()
    if raw:
        return raw
    m = re.search(r"\bcontributor article for\s+(\S+)", details or "", re.I)
    return m.group(1).strip(".,") if m else ""


def run(task: dict) -> dict:
    from inbound import articles
    from ..autopilot import inbound_content as ic
    folder = _folder(task)
    payload = store.payload_of(task)
    inputs = payload.get("inputs") or {}
    details = str(payload.get("details") or "")
    p = ic.profile_now()
    why = ic.profile_problem(p)
    if why:
        return {"ok": False, "problem": why, "run_dir": str(folder)}
    host = _site_of_ask(inputs, details)
    kind = "contributor" if host else "blog"
    if kind == "blog" and articles.video_first(p):
        return {"ok": False, "problem": articles.VIDEO_FIRST_NOTE, "run_dir": str(folder)}
    guidelines = str(inputs.get("guidelines") or "").strip()
    if kind == "contributor" and not guidelines:
        m = re.search(r"(?is)\bguidelines?\s*:\s*(.+)$", details)
        guidelines = m.group(1).strip() if m else ""
    topic = str(inputs.get("topic") or inputs.get("keyword") or "").strip()
    fmt = str(inputs.get("format") or "").strip().lower()
    return produce(p, task=task, kind=kind, topic_text=topic, host=host, guidelines=guidelines, details=details,
                   allow=may_spend(task), fmt=fmt, folder=folder)


def render(task: dict, result: dict) -> str:
    if result.get("refused"):
        out = ["Not written: %s." % str(result["refused"]).rstrip(".")]
        out.append("Ask with a narrower question if this is a different angle.")
        return "\n".join(out)
    if not result.get("ok"):
        lines = ["No article yet: %s." % str(result.get("problem") or "no reason given").rstrip(".")]
        for s in (result.get("skipped") or [])[:3]:
            lines.append("Passed over: %s (%s)." % (s.get("keyword"), str(s.get("why") or "").rstrip(".")))
        return "\n".join(lines)
    t = result.get("topic") or {}
    if result["kind"] == "blog":
        lines = ["Blog post written%s: %s (%s words, reading grade %.1f, %d question sections, %d table)." % (
            " and NEEDS A PERSON" if result.get("needs_person") else "", result["title"],
            "{:,}".format(result.get("words", 0)), float(result.get("grade") or 0), result.get("questions", 0),
            result.get("tables", 0))]
        lines.append("Topic: %s (from %s: %s)." % (t.get("keyword"), str(t.get("source") or "").replace("_", " "),
                                                  str(t.get("why") or "").rstrip(".")))
    else:
        lines = ["Contributor article for %s written%s: %s (%s words, reading grade %.1f)." % (
            result.get("host"), " and NEEDS A PERSON" if result.get("needs_person") else "", result["title"],
            "{:,}".format(result.get("words", 0)), float(result.get("grade") or 0))]
        lines.append("No link, no pitch, no price in it; the author line is %s." % (result.get("bio") or "left out, as the host asks"))
    r = result.get("research") or {}
    if r.get("used") and r["used"] != "none":
        lines.append("Research: the results page (%s), %d People Also Ask question%s, %d top page%s read for headings, "
                     "%d source page%s cited." % ("DataForSEO" if r["used"] == "dataforseo" else "SerpApi",
                                                 len(r.get("paa") or []), "" if len(r.get("paa") or []) == 1 else "s",
                                                 len(r.get("rivals") or []), "" if len(r.get("rivals") or []) == 1 else "s",
                                                 int(result.get("cited") or 0), "" if int(result.get("cited") or 0) == 1 else "s"))
    else:
        lines.append("%s." % str((r.get("notes") or ["Not researched"])[0]).rstrip(".")[:300].capitalize())
    if result.get("needs_person"):
        lines.append("Needs a person (%d): %s." % (len(result.get("problems") or []),
                                                   "; ".join(str(x)[:140] for x in (result.get("problems") or [])[:3])))
    else:
        lines.append("Every check passed (dashes, copy rules, questions, one table, the main search, reading grade, "
                     "length, every number grounded, the business's claims, the doorway check).")
    slots = int(result.get("story_slots") or 0) + int(result.get("fact_slots") or 0)
    if slots:
        lines.append("Fill %d slot%s before it goes live: %d story, %d fact." % (
            slots, "" if slots == 1 else "s", int(result.get("story_slots") or 0), int(result.get("fact_slots") or 0)))
    if result.get("batch") and result.get("batch_kind") == "article":
        what = ("copies it into blog.repo_path's src/content/blog (never git)" if result.get("format") == "astro"
                else "marks it ready; the files are the deliverable")
        lines.append("Staged as batch %s: `release batch %s` then `confirm %s`. The release %s. Nothing is published." % (
            result["batch"], result["batch"], result["batch"], what))
    elif result.get("batch") and result.get("batch_kind") == "blog_draft":
        lines.append("Staged as WordPress draft batch %s (made on a live box only, never published)." % result["batch"])
    lines.append("Cost: $%.2f (model $%.3f, research $%.3f)." % (float(result.get("usd") or 0),
                                                                float(result.get("model_usd") or 0),
                                                                float(result.get("research_usd") or 0)))
    shown = [("%s: %s" % (n, u)) if u else n for n, u in [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]]
    if shown:
        lines.append("Files: " + "; ".join(shown))
    return "\n".join(ln[:590] for ln in lines)
