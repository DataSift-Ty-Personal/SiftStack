"""Full articles written by a model and held to the rules in code (Remy, round 5, 2026-12-08).

Two kinds of article:

  blog         a post for the business's own site. The topic, first found wins unless the ask names one: a question
               AI answers leave the business out of, a keyword map post that is missing or weak (highest priority
               first), the SEO plan's next spoke and the content calendar's week, then a seller avatar's topic nobody
               has written yet. A topic an existing post already covers is passed over, with the post to improve.
  contributor  an article for another site that said yes to a contributor pitch, written for that site's readers:
               no link in its body, no anchor text chosen by us, no pitch, no price. The author line is the business's
               name and site and nothing else, and only where the host's guidelines allow one. The reason is Google's
               link spam policy: an article written to place links on another site counts as link spam.

The model writes the whole article (the registry's "inbound_articles" job, else "inbound_drafts"). The code checks it;
a failing article goes back once with the problems named, and one that still fails ships as a draft marked "needs a
person" with the list. Nothing here publishes or sends. release_astro, which a named person's release calls, copies one
finished post into a local Astro repo (never over a file, never git).

Portable: standard library and the inbound modules (siteaudit reads pages with requests); nothing from agents.

    pick_topic(...)        the next blog topic and the ones after it, with what was passed over and why
    research(...)          the main search's results page and People Also Ask questions, the headings of the top three
                           pages and the authority pages a local fact may come from (paid only through the clients a
                           caller passes)
    write(...)             the prompt, the model call, the free cleanup, the checks and one retry
    check(...)             every code check: {"block": [...], "warn": [...], "stats": {...}}
    astro_text / markdown_text / html_text   the deliverables
    release_astro(...)     one post into <repo_path>/src/content/blog/<slug>.md
"""
from __future__ import annotations

import hashlib
import html as _html
import json
import os
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

try:
    import model_registry
except ImportError:  # pragma: no cover (a skill folder without the registry)
    model_registry = None  # type: ignore

from . import avatars, compliance, content, drafts, linkgraph, links, onpage, pagecheck, siteaudit, textrules, videoblog
from . import brief as brief_mod

KINDS = ("blog", "contributor")
FORMATS = ("markdown", "html", "astro", "wordpress")
DEFAULT_FORMAT = "markdown"
BLOG_WORDS = (1200, 2200)           # TASK_K round 5: a blog post runs 1,200 to 2,200 words
CONTRIBUTOR_WORDS = (800, 1400)     # TASK_K round 5: a host's band when its guidelines name none
GRADE_MAX = 8.0                     # Flesch-Kincaid grade, computed in code
MIN_QUESTIONS = 3                   # question headings a blog post needs
DENSITY_MAX = videoblog.DENSITY_MAX  # the main search's share of the words (the video post's cap)
SIBLING = pagecheck.DOORWAY         # at least 50% different from every post and earlier draft (5-word shingles)
COPY_RUN = 12                       # this many words in a row shared with a source page reads as copied
ANSWER_WORDS = 45                   # the first sentence under a question heading answers it, inside this many words
MAX_USD = 0.50                      # one article's cap (INBOUND_ARTICLE_MAX_USD), research and model together
RESEARCH_USD = 0.05                 # the part of it research may take (DataForSEO, SerpApi)
MAX_SEARCHES = 2                    # SerpApi searches one article may make (when DataForSEO is not set up)
MAX_TOKENS = 9000
SOURCE_CHARS = 3500                 # characters of each source page the model reads
MODEL_JOB, FALLBACK_JOB = "inbound_articles", "inbound_drafts"
CTA_MARK = "[[CTA]]"
IMAGE_DIR = "/images/blog/"
ASTRO_KEYS = ("title", "description", "pubDate", "updatedDate", "heroImage", "author", "tags")
ASTRO_REQUIRED = ("title", "description", "pubDate")

DASH_CHARS = textrules.DASHES
STORY_SLOT = re.compile(r"\[Story:[^\]\n]{2,600}\]")
FACT_SLOT = re.compile(r"\[Fact needed:[^\]\n]{2,600}\]")
LINK_MD = re.compile(r"(?<!!)\[([^\]\n]{1,200})\]\(([^)\s]+)\)")
TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LIST_ITEM = re.compile(r"^([-*+]|\d{1,3}[.)])\s+(.*)$")
FAQ_HEAD = re.compile(r"^(frequently asked questions|faqs?|common questions|questions people ask|more questions)\b", re.I)
SOURCES_HEAD = re.compile(r"^(sources?|sources used|references)\s*:?$", re.I)
WORD = re.compile(r"[a-z0-9']+")
QWORDS = ("how", "what", "when", "where", "why", "who", "which", "can", "do", "does", "is", "are", "should", "will",
          "would", "could", "did", "has", "have")
GENERIC = frozenset(videoblog.STOP) | frozenset(QWORDS) | frozenset((
    "much", "will", "being", "get", "getting", "make", "need", "know", "thing", "things", "way", "ways", "should",
    "would", "could", "really", "tips", "guide", "step", "steps", "not", "dont", "don't", "s", "after", "before"))
FIRST_PERSON = re.compile(r"\b(my|me|i|i'm|i've|i'd)\b", re.I)
WE = re.compile(r"\b(we|we've|we're|we'll|we'd|our|ours|us)\b", re.I)
# A sentence about the business that says one of these is a claim: it must be in the brief or the profile.
CLAIM = re.compile(r"\b(\d[\d,.]*\+?|dozens|hundreds|thousands|countless|founded|established|reviews?|ratings?|rated|"
                   r"stars?|accredited|a\+|bbb|licensed|certified|bonded|award\w*|family[- ]owned|locally[- ]owned|"
                   r"veteran[- ]owned|trusted|experts?|expertise|specialists?|guarantee\w*|promise\w*)\b", re.I)
# A court or an office is a local fact: it comes from a source page or it is a [Fact needed] slot.
OFFICE = re.compile(r"\b((?:[A-Z][a-z]+ )?(?:Chancery|Probate|Circuit|Sessions|Juvenile|Bankruptcy|Housing|Superior|"
                    r"District|Municipal|Family|Small Claims) Court|Clerk and Master|Register of Deeds|Recorder of Deeds|"
                    r"Property Assessor|Assessor of Property|County Trustee|Trustee's Office|Codes? Enforcement|"
                    r"County Clerk|Clerk of (?:the )?Court)\b")
# An anecdote: a seller, a family or a deal the post tells a story about. Only a story a person gave may be told.
# ("a family who inherits a house" describes a situation; "a family we worked with" tells a story.)
ANECDOTE = re.compile(
    r"\b((a|one|another) (family|seller|homeowner|client|couple|widow|widower|landlord|investor|man|woman|lady|"
    r"gentleman|veteran|retiree|mother|father|son|daughter|brother|sister|owner) (we (worked with|helped|met|bought from|"
    r"spoke with|talked to|talked with)|who (called|came to|contacted|emailed|texted|reached) us|"
    r"(called|came to|contacted) us)|"
    r"we (recently )?(helped|worked with|met with) (a|one|another|this|that) |"
    r"we (recently )?bought (a|the|their|her|his) (house|home) (from|in|on|last)|"
    r"(last|this past) (year|month|week|spring|summer|fall|autumn|winter),? (we|a family|a seller|one seller|a homeowner))",
    re.I)
CONTRIB_PITCH = re.compile(
    r"\b(we buy|we purchase|buy your (house|home)|cash offer from (us|me)|our company|my company|our team|"
    r"contact (us|me)|call (us|me)|text (us|me)|reach (out to )?(us|me)|get (a|an|your) (free |fair )?(cash )?offer|"
    r"visit (our|my)|our website|my website|sell (it|your house|your home) to (us|me))\b", re.I)
# .us alone is any business's domain (a rival buyer's site ran on one, live 2026-12-08); a government's sits under a
# state's two letters (knoxcounty.tn.us, state.tn.us).
AUTHORITY_TLD = re.compile(r"\.(gov|edu|mil)$|\.gov\.[a-z]{2}$|\.[a-z]{2}\.us$")
AUTHORITY_WORD = re.compile(r"(county|court|clerk|trustee|assessor|deeds|cityof|stateof)")

ASK = None          # tests: ASK(system, user) -> (text, tokens_in, tokens_out); inbound.drafts.ASK is read first


# ---------------------------------------------------------------------- small helpers
def _norm(text) -> str:
    return " ".join(str(text or "").split())


def _clip(text: str, n: int) -> str:
    t = _norm(text)
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."


def _host(url: str) -> str:
    u = str(url or "").strip()
    if not u:
        return ""
    if "://" not in u:
        u = "https://" + u
    return (urlparse(u).netloc or "").lower().removeprefix("www.")


def _stem(w: str) -> str:
    w = w.lower().strip("'")
    for suf in ("ing", "ed"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[:-len(suf)]
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    return w


def _slug_words(url: str) -> str:
    path = urlparse(str(url or "")).path.rstrip("/")
    return path.rsplit("/", 1)[-1].replace("-", " ").replace("_", " ")


def clip_slug(text: str, limit: int = 60) -> str:
    """A slug of lowercase words and hyphens, cut to `limit` characters at a hyphen, never inside a word (a real run's
    61-character slug had come out as '...knox-county-t')."""
    s = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    while len(s) > limit and "-" in s:
        s = s.rsplit("-", 1)[0]
    return s[:limit].strip("-")


def _place_words(profile: dict | None) -> set[str]:
    pl = content.places_of(profile or {})
    names = list(pl["counties"]) + list(pl["cities"]) + list(pl["neighborhoods"]) + [pl["state"], pl["state_name"],
                                                                                       pl["base_city"]]
    out = {"county", "city", "tn", "tennessee"}
    for n in names:
        out |= set(re.findall(r"[a-z]+", str(n or "").lower()))
    return out


AS_IS = re.compile(r"\bas[\s-]+is\b")


def key_words(text: str, profile: dict | None = None) -> list[str]:
    """The words that say what a topic is about, stemmed: no question or filler words, no place, no number. "As is"
    is one word here: both halves are stop words, and without it a post about selling as is never matched the
    site's own "sell house as is" page."""
    places = _place_words(profile)
    out: list[str] = []
    for w in WORD.findall(AS_IS.sub(" asis ", str(text or "").lower())):
        w = w.strip("'")
        if len(w) < 2 or w in GENERIC or w in places or w.isdigit():
            continue
        s = _stem(w)
        if s not in out:
            out.append(s)
    return out


def _hit(n: str, have: set[str]) -> bool:
    if n in have:
        return True
    return any(min(len(n), len(h)) >= 4 and (h.startswith(n) or n.startswith(h)) for h in have)


def file_sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_cap() -> float:
    try:
        return max(0.0, float(os.environ.get("INBOUND_ARTICLE_MAX_USD") or MAX_USD))
    except ValueError:
        return MAX_USD


# ---------------------------------------------------------------------- the model
def model_job() -> str:
    """The registry's article job when it is there, else the drafts job (so an install whose registry predates the
    article writer still writes, on the drafts model, and says so)."""
    if model_registry is None:
        return FALLBACK_JOB
    try:
        model_registry.job(MODEL_JOB)
        return MODEL_JOB
    except KeyError:
        return FALLBACK_JOB


def model_id() -> str:
    return model_registry.model(model_job()) if model_registry is not None else ""


def enabled() -> bool:
    """A model can write: a test fake, or the inbound drafts switch on with a model key and the registry."""
    return bool(ASK or drafts.ASK or drafts.enabled())


def call_cost(tin: int, tout: int) -> float:
    if model_registry is None:
        return 0.0
    p_in, p_out = model_registry.price(model_id())[:2]
    return (int(tin) * p_in + int(tout) * p_out) / 1e6


def estimate_call(system: str, user: str, max_tokens: int = MAX_TOKENS) -> float:
    """What one call may cost at most: the prompt (about 3.5 characters a token) and a full answer."""
    tin = int((len(system or "") + len(user or "")) / 3.5) + 1
    return call_cost(tin, max_tokens)


def _ask_model(system: str, user: str, max_tokens: int = MAX_TOKENS) -> tuple[str, int, int]:
    import anthropic
    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))
    model = model_id()
    base = dict(model=model, system=system, messages=[{"role": "user", "content": user}], max_tokens=max_tokens)
    off = model_registry.thinking_off(model) if model_registry is not None else None
    try:
        msg = client.messages.create(**({"thinking": off} if off else {}), **base)
    except anthropic.BadRequestError:
        msg = client.messages.create(**base)
    u = getattr(msg, "usage", None)
    tin, tout = int(getattr(u, "input_tokens", 0) or 0), int(getattr(u, "output_tokens", 0) or 0)
    if getattr(msg, "stop_reason", "") in ("refusal", "max_tokens"):
        return "", tin, tout
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text").strip()
    return text, tin, tout


def _call(system: str, user: str) -> tuple[str, float]:
    ask = ASK or drafts.ASK
    if ask:
        text, tin, tout = ask(system, user)
    else:
        text, tin, tout = _ask_model(system, user, MAX_TOKENS)
    return str(text or ""), call_cost(tin, tout)


# ---------------------------------------------------------------------- the site's posts and pages
def sitemap_urls(site: str, *, http=None, limit: int = 500) -> list[str]:
    """Every page URL the site's sitemaps list (robots.txt's Sitemap: lines first, then /sitemap.xml,
    /sitemap-index.xml and /sitemap_index.xml), one level of sitemap index read, the site's own host only. A few
    read-only GETs to the business's own public site; [] when it cannot be read."""
    if not site:
        return []
    root = urlparse(site if "://" in site else "https://" + site)
    base = "%s://%s" % (root.scheme or "https", root.netloc)
    host = root.netloc.lower().removeprefix("www.")
    if http is None:
        import requests
        http = requests.Session()
        http.headers.update({"User-Agent": siteaudit.UA})
    loc = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
    maps: list[str] = []
    try:
        r = http.get(base + "/robots.txt", timeout=20)
        if getattr(r, "status_code", 0) == 200:
            maps = [m.strip() for m in re.findall(r"(?im)^\s*sitemap:\s*(\S+)", r.text or "")]
    except Exception:  # noqa: BLE001  (no robots.txt: the usual names below)
        maps = []
    maps += [base + p for p in ("/sitemap.xml", "/sitemap-index.xml", "/sitemap_index.xml") if base + p not in maps]
    pages: list[str] = []
    seen_maps: set[str] = set()
    queue = list(maps)
    depth_left = 12
    while queue and depth_left > 0:
        sm = queue.pop(0)
        if sm in seen_maps:
            continue
        seen_maps.add(sm)
        depth_left -= 1
        try:
            r = http.get(sm, timeout=20)
        except Exception:  # noqa: BLE001
            continue
        if getattr(r, "status_code", 0) != 200:
            continue
        for u in loc.findall(r.text or ""):
            if _host(u) != host:
                continue
            if u.lower().split("?")[0].endswith(".xml"):
                queue.append(u)
            elif u not in pages:
                pages.append(u)
        if pages and not any(q for q in queue if q not in seen_maps):
            break
    return pages[:limit]


def posts_from(pages=(), urls=(), records=(), article_drafts=()) -> list[dict]:
    """The site's posts and the articles already written, as {url, title, text, keyword, from}: the crawl's post
    pages (their own copy), post URLs the sitemap lists that the crawl did not read (the slug's words as a title),
    the post record (drafts and published) and earlier article drafts."""
    out: list[dict] = []
    seen: set[str] = set()

    def add(row: dict) -> None:
        k = siteaudit.url_key(row.get("url") or "") if row.get("url") else "title:" + _norm(row.get("title")).lower()
        if not k or k in seen:
            return
        seen.add(k)
        out.append(row)

    for pg in pages or []:
        u = str(pg.get("url") or "")
        try:
            ok = 0 < int(pg.get("status") or 0) < 400
        except (TypeError, ValueError):
            ok = False
        if not u or not ok or not onpage.POST_PATH.search(onpage.path_of(u)):
            continue
        h1 = onpage.h1s_of(pg)
        title = h1[0] if h1 else ([s for s in onpage.SEP_RX.split(onpage.title_of(pg)) if s.strip()] or [""])[0].strip()
        text = pg.get("body_text") or " ".join(str(x) for x in pg.get("paragraphs") or []) or pg.get("text") or ""
        add({"url": u, "title": title, "text": str(text), "from": "site"})
    for u in urls or []:
        if onpage.POST_PATH.search(onpage.path_of(str(u))):
            add({"url": str(u), "title": _slug_words(u), "text": "", "from": "sitemap"})
    for r in records or []:
        u = str(r.get("url") or r.get("planned_url") or "")
        add({"url": u, "title": str(r.get("title") or ""), "text": "", "keyword": r.get("keyword") or "",
             "from": "the post record (%s)" % (r.get("status") or "draft")})
    for d in article_drafts or []:
        b = d.get("body") or {}
        add({"url": str(b.get("url") or ""), "title": str(b.get("title") or d.get("subject") or ""),
             "text": str(b.get("text") or ""), "keyword": b.get("keyword") or "",
             "from": "an earlier article draft (#%s)" % d.get("id")})
    return out


def covered_by(text: str, posts, profile: dict | None = None) -> dict | None:
    """The post that already covers a topic: three quarters or more of the topic's own words (and at least two) in
    the post's title or slug, and at least half of the post's own words (its slug's, else its title's) in the topic,
    so a narrower post never covers a broader topic ('Who buys a house two owners want to sell as is' leaves 'who
    buys houses as is' open: a real run's plan had skipped it). None when no post does."""
    need = key_words(text, profile)
    if len(need) < 2:
        return None
    best = None
    for p in posts or []:
        have = set(key_words(" ".join([str(p.get("title") or ""), _slug_words(p.get("url") or "")]), profile))
        if not have:
            continue
        hit = sum(1 for n in need if _hit(n, have))
        share = hit / float(len(need))
        if hit < 2 or share < 0.75:
            continue
        own = key_words(_slug_words(p.get("url") or ""), profile) or key_words(str(p.get("title") or ""), profile)
        if own and sum(1 for o in own if _hit(o, set(need))) / float(len(own)) < 0.5:
            continue
        if best is None or share > best[0]:
            best = (share, p)
    return dict(best[1], share=round(best[0], 2)) if best else None


# ---------------------------------------------------------------------- the topic
ASK_LEAD = re.compile(r"^\s*(please\s+)?(write|draft|make|create)\s+(me\s+)?(a|an|the|one)?\s*(new\s+)?(full\s+)?"
                      r"(blog\s+)?(post|article|blog)\s+(about|on|for|answering|that answers)\s+", re.I)


def _cand(text: str, profile: dict, *, source: str, why: str, title: str = "", question: str = "", avatar: str = "",
          place: str = "", evidence: dict | None = None, ref: dict | None = None) -> dict:
    raw = _norm(ASK_LEAD.sub("", str(text or ""))).strip(" .")
    keyword = raw.lower().rstrip("?").strip()
    first = keyword.split(" ", 1)[0] if keyword else ""
    q = _norm(question)
    if not q and first in QWORDS:
        q = textrules.sentence_case(raw.rstrip("?")) + "?"
    aid = avatar if avatar in avatars.ORDER else (avatars.avatar_of_words(" ".join([keyword, title])) or avatars.GENERAL)
    pl = content.places_of(profile)
    place = _norm(place) or content.find_place(" ".join([raw, title]), profile) or content.default_place(pl, "city")
    t = content.match_topic(" ".join([keyword, title]))
    return {"keyword": keyword, "question": q, "title": _norm(title), "source": source, "why": why,
            "avatar": aid if aid in avatars.ORDER else avatars.GENERAL, "place": place,
            "topic_id": t["id"] if t else "", "evidence": evidence or {}, "ref": ref or {}}


def candidates(profile: dict, *, content_gaps=(), keyword_map=(), plan_gaps=(), calendar_week=None,
               sizing: dict | None = None) -> list[dict]:
    """Every blog topic in the order the brief gives: (a) the questions AI answers leave the business out of, (b) the
    keyword map's post rows that are missing or weak, highest priority first, (c) the SEO plan's missing spokes and
    the content calendar's week, (d) each seller avatar's topics."""
    biz = (profile.get("business") or {}).get("name") or "the business"
    out: list[dict] = []
    for g in content_gaps or []:
        q = _norm((g or {}).get("question"))
        if not q:
            continue
        # The main search is the question's first sentence ("Who buys houses as is in Knoxville, TN?" out of "... I
        # am moving and need to sell quickly."); the post still answers the whole question.
        first = re.split(r"(?<=[?.!])\s+", q)[0].strip()
        main = first if len(first.split()) >= 3 else q
        out.append(_cand(main.rstrip("?.! "), profile, source="content_gap", question=q if q[-1:] in "?.!" else q + "?",
                         why="AI answers to this question leave %s out" % biz, avatar=g.get("avatar") or "",
                         evidence={"engines": list(g.get("engines") or [])}, ref={"gap_id": g.get("id")}))
    rows = [r for r in keyword_map or [] if isinstance(r, dict) and r.get("page_type") == "post" and r.get("keyword")
            and r.get("status") in ("missing", "weak") and r.get("main", True)]
    rows = sorted(rows, key=lambda r: (r.get("priority") is None, -float(r.get("priority") or 0),
                                       r.get("volume") is None, -float(r.get("volume") or 0)))
    for r in rows:
        why = ("the keyword map has no post for it" if r["status"] == "missing" else
               "the keyword map calls the page for it weak (%s)" % _clip(r.get("why") or "it ranks past page one", 80))
        ev = {k: r.get(k) for k in ("volume", "volume_scope", "priority", "status", "target_url") if r.get(k) not in (None, "")}
        out.append(_cand(r["keyword"], profile, source="keyword_map", why=why, avatar=r.get("cluster") or "",
                         place=r.get("place") or "", evidence=ev))
    for s in plan_gaps or []:
        kw = _norm(s.get("keyword") or s.get("post") or s.get("video"))
        if not kw:
            continue
        out.append(_cand(kw, profile, source="seo_plan", title=s.get("post") or s.get("video") or "",
                         question=s.get("question") or "", avatar=s.get("avatar") or "",
                         why="the SEO plan's next missing spoke in the %s cluster" % (s.get("name") or "general").lower()))
    v = (calendar_week or {}).get("video") or {}
    t = content.BY_ID.get(str(v.get("topic") or ""))
    if t:
        place = _norm(v.get("place"))
        out.append(_cand("%s %s" % (t["subject"], place), profile, source="calendar", title=v.get("title") or "",
                         avatar=videoblog.BANK_AVATAR.get(t["id"], ""), place=place,
                         why="the content calendar's video for the week of %s (its post)" % (calendar_week or {}).get("starts", "")))
    pl = content.places_of(profile)
    base = pl["base_city"] or content.default_place(pl, "city")
    for aid in avatars.ranked(sizing):
        card = avatars.get(aid)
        phrases = list((card.get("google") or {}).get("phrase") or []) or [card.get("name") or aid]
        for title in card.get("content") or []:
            tw = set(key_words(title))
            ph = max(phrases, key=lambda x: len(set(key_words(x)) & tw))
            out.append(_cand("%s %s" % (ph, base), profile, source="avatar", title=title, avatar=aid, place=base,
                             why="the %s seller's topic, not written yet" % str(card.get("name") or aid).lower()))
    return out


def pick_topic(profile: dict, *, ask: str = "", posts=(), content_gaps=(), keyword_map=(), plan_gaps=(),
               calendar_week=None, sizing: dict | None = None, skip=()) -> dict:
    """{"topic", "queue" (the next ones), "skipped" ([{keyword, source, post, why}]), "covered" (for an ask)}. A topic
    an existing post or an earlier article already covers is passed over (the ask is refused) with the post to
    improve instead."""
    posts = list(posts or [])
    done_kw = {_norm(p.get("keyword")).lower() for p in posts if p.get("keyword")}
    if _norm(ask):
        cand = _cand(ask, profile, source="ask", why="asked for by name")
        hit = covered_by(cand["keyword"], posts, profile)
        if hit or cand["keyword"] in done_kw:
            hit = hit or next(p for p in posts if _norm(p.get("keyword")).lower() == cand["keyword"])
            return {"topic": None, "queue": [], "covered": hit,
                    "skipped": [{"keyword": cand["keyword"], "source": "ask", "post": hit.get("url") or hit.get("title"),
                                 "why": "%s already covers it: improve that post instead" % (hit.get("url") or hit.get("title"))}]}
        return {"topic": cand, "queue": [], "skipped": [], "covered": None}
    good: list[dict] = []
    skipped: list[dict] = []
    seen: set[str] = set(_norm(s).lower() for s in skip or [])
    for c in candidates(profile, content_gaps=content_gaps, keyword_map=keyword_map, plan_gaps=plan_gaps,
                        calendar_week=calendar_week, sizing=sizing):
        k = c["keyword"]
        if not k or k in seen:
            continue
        seen.add(k)
        if k in done_kw:
            skipped.append({"keyword": k, "source": c["source"], "post": "", "why": "an article for it was written already"})
            continue
        hit = covered_by(" ".join([k, c.get("title") or ""]) if c["source"] in ("avatar", "calendar") else k, posts, profile)
        if hit:
            where = hit.get("url") or hit.get("title")
            skipped.append({"keyword": k, "source": c["source"], "post": where,
                            "why": "%s already covers it: improve that post instead" % where})
            continue
        good.append(c)
        if len(good) >= 4:
            break
    return {"topic": good[0] if good else None, "queue": good[1:], "skipped": skipped, "covered": None}


# ---------------------------------------------------------------------- research
def is_authority(domain: str, extra=()) -> bool:
    """A page a local fact may come from: a government, court, school or military site, a county or court site on
    .org (knoxcounty.org style), or a domain the owner listed (blog.source_domains)."""
    d = str(domain or "").lower().removeprefix("www.")
    if not d:
        return False
    if any(d == str(x).lower().removeprefix("www.") or d.endswith("." + str(x).lower().removeprefix("www."))
           for x in extra or [] if x):
        return True
    if AUTHORITY_TLD.search(d):
        return True
    labels = d.split(".")
    # the name the site registered (rod.knoxcounty.org is knoxcounty), not its first label
    return d.endswith(".org") and len(labels) >= 2 and bool(AUTHORITY_WORD.search(labels[-2]))


def location_name(profile: dict) -> str:
    pl = content.places_of(profile or {})
    city = pl["base_city"] or (pl["cities"][0] if pl["cities"] else "")
    parts = [x for x in (city, pl["state_name"], "United States") if x]
    return ",".join(parts)


def _serp_organic(answer: dict) -> tuple[list[dict], list[dict]]:
    org = [{"rank": int(r.get("position") or i + 1), "url": str(r.get("link") or ""), "domain": _host(r.get("link") or ""),
            "title": str(r.get("title") or ""), "description": str(r.get("snippet") or ""), "url_exact": True}
           for i, r in enumerate(answer.get("organic_results") or []) if r.get("link")]
    paa = [{"question": str(q.get("question") or ""), "url": str(q.get("link") or ""), "domain": _host(q.get("link") or ""),
            "answer": str(q.get("snippet") or ""), "url_exact": True}
           for q in answer.get("related_questions") or [] if q.get("question")]
    return org, paa


def exact(row: dict) -> bool:
    """Whether a result's url is the page itself. DataForSEO marks url_exact False when Google hid the page behind its
    own redirect link and only the site could be read (dataforseo.site_of): such a url is the site's home page, so it
    is never fetched; its title and site are research on their own. A row without the flag (SerpApi, a test) is exact."""
    return (row or {}).get("url_exact", True) is not False


def _domain(row: dict) -> str:
    return (str((row or {}).get("domain") or "") or _host((row or {}).get("url") or "")).lower().removeprefix("www.")


def research(topic: dict, profile: dict, *, dfs=None, serp=None, fetch=None, pages: int = 3, sources: int = 2,
             paa_clicks: int = 2, extra_sources=()) -> dict:
    """What the main search shows and what a fact may rest on. dfs (a DataForSEO client) and serp (a SerpApi
    client) are the paid calls a caller allows; with neither nothing is searched and the answer says so. fetch(url)
    reads one page (siteaudit.fetch_page: robots.txt obeyed).

    DataForSEO is the results page and its People Also Ask questions (the cheap call). Google now hides most result
    addresses behind its own redirect links there (url_exact False: only the site is known), and such a result is
    never fetched; when the top pages are hidden, ONE SerpApi search (whose results still carry the pages' own
    addresses) gives the top three pages to read. Returns {used, pages_from, query, organic, paa, related, rivals
    ([{url, title, h2, h3}]: headings only), hidden ([{rank, title, domain}]: results whose page was not known),
    sources ([{id, url, title, text}]: authority pages a fact may come from), notes, usd, searches, fetched}."""
    out = {"used": "none", "pages_from": "", "query": topic.get("keyword") or "", "organic": [], "paa": [],
           "related": [], "rivals": [], "hidden": [], "sources": [], "notes": [], "usd": 0.0, "searches": 0,
           "fetched": 0}
    query = out["query"]
    if not query:
        return out
    own = _host(((profile or {}).get("business") or {}).get("site") or "")
    loc = location_name(profile)
    dfs_before = float(getattr(dfs, "spent", 0.0) or 0.0) if dfs is not None else 0.0
    paid_before = int(getattr(serp, "paid", 0) or 0) if serp is not None else 0
    serp_ok = serp is not None and (not hasattr(serp, "ready") or serp.ready())

    def by_dfs(q: str, paa: int):
        if dfs is None:
            return None
        try:
            code = dfs.location_code(loc) if hasattr(dfs, "location_code") else None
            ans = dfs.organic(q, location_code=code, depth=10, paa_clicks=paa)
            return list(ans.get("organic") or []), list(ans.get("paa") or []), list(ans.get("related") or [])
        except Exception as exc:  # noqa: BLE001  (a refused or failed call: SerpApi next, else nothing)
            out["notes"].append("DataForSEO did not answer for '%s' (%s)" % (_clip(q, 60), _clip(str(exc), 120)))
            return None

    def by_serp(q: str):
        if not serp_ok:
            return None
        try:
            ans = serp.google(q, location=loc.replace(",", ", "), num=10)
            org, pq = _serp_organic(ans or {})
            rel = [str(r.get("query") or "") for r in (ans or {}).get("related_searches") or [] if r.get("query")]
            return org, pq, rel
        except Exception as exc:  # noqa: BLE001
            out["notes"].append("SerpApi did not answer for '%s' (%s)" % (_clip(q, 60), _clip(str(exc), 120)))
            return None

    got = by_dfs(query, paa_clicks)
    if got is not None:
        out["used"] = "dataforseo"
    else:
        got = by_serp(query)
        if got is not None:
            out["used"] = "serpapi"
    if got is None:
        if dfs is None and serp is None:
            out["notes"].append("not researched: no paid search was allowed on this run, so the results page, the People "
                                "Also Ask questions and the top pages' headings were not read")
        return _research_cost(out, dfs, serp, dfs_before, paid_before)
    organic, paa, related = got
    for o in organic:
        o["domain"] = _domain(o)
    out["organic"] = [o for o in organic if o.get("domain") or o.get("url") or o.get("title")][:10]
    out["paa"] = [p for p in paa if p.get("question")][:10]
    out["related"] = [r for r in related if r][:10]
    skip_hosts = set(links.SOCIAL) | set(links.DIRECTORIES)

    def other(o: dict) -> bool:
        d = o.get("domain") or ""
        return bool(d) and d != own and not any(d == h or d.endswith("." + h) for h in skip_hosts)

    def readable(rows) -> list[dict]:
        return [o for o in rows if other(o) and exact(o) and o.get("url")]
    # The top pages' headings come only from results whose address is the page itself. A result Google hid behind its
    # own redirect link gives its title and site and is never fetched (its url is only the site's home page).
    top = [o for o in out["organic"] if other(o)][:max(0, pages)]
    rivals = readable(out["organic"])[:max(0, pages)]
    pages_rows = list(out["organic"])
    if any(not exact(o) for o in top) and len(rivals) < max(0, pages) and out["used"] == "dataforseo":
        more = by_serp(query)
        if more is not None:
            for o in more[0]:
                o["domain"] = _domain(o)
            pages_rows = more[0]
            rivals = readable(more[0])[:max(0, pages)]
            out["pages_from"] = "serpapi"
            out["notes"].append("DataForSEO's results hid the top pages behind Google's redirect links, so the top pages "
                                "came from one SerpApi search")
    out["pages_from"] = out["pages_from"] or (out["used"] if rivals else "")
    read_domains = {o["domain"] for o in rivals}
    out["hidden"] = [{"rank": o.get("rank"), "title": _norm(o.get("title")), "domain": o["domain"]}
                     for o in top if not exact(o) and o["domain"] not in read_domains]
    if out["hidden"] and not rivals:
        out["notes"].append("Google hid the top pages' addresses behind its own redirect links, so their headings were "
                            "not read; their titles and sites were used instead")
    auth = [o for o in pages_rows + out["organic"] if o.get("domain") != own and exact(o) and o.get("url")
            and is_authority(o["domain"], extra_sources)]
    if not auth and sources > 0:
        core = " ".join(key_words(query)[:5]) or query
        pl = content.places_of(profile or {})
        gov_q = "%s %s site:gov" % (core, pl["state_name"] or "")
        extra = by_dfs(gov_q, 0)
        rows = list(extra[0]) if extra is not None else []
        auth = [o for o in rows if o.get("url") and exact(o) and is_authority(_domain(o), extra_sources)]
        if not auth and serp_ok:
            hidden_gov = any(not exact(o) and is_authority(_domain(o), extra_sources) for o in rows)
            if hidden_gov or extra is None:
                more = by_serp(gov_q)
                auth = [o for o in (more[0] if more else []) if o.get("url") and is_authority(_domain(o), extra_sources)]
        if not auth and any(not exact(o) and is_authority(_domain(o), extra_sources) for o in rows):
            out["notes"].append("Google hid the government pages' addresses behind its own redirect links, so none "
                                "could be read as a source")
    fetch = fetch or (lambda u: siteaudit.fetch_page(u, timeout=20))
    wanted: list[tuple[dict, bool, bool]] = []
    for o in rivals:
        wanted.append((o, True, is_authority(o["domain"], extra_sources)))
    for o in auth:
        if len([w for w in wanted if w[2]]) >= sources:
            break
        if any(w[0]["url"] == o["url"] for w in wanted):
            continue
        wanted.append((o, False, True))
    n = 0
    for o, rival, authority in wanted:
        try:
            pg = fetch(o["url"]) or {}
        except Exception as exc:  # noqa: BLE001  (one page that does not answer is said, not raised)
            out["notes"].append("could not read %s (%s)" % (o["url"], _clip(str(exc), 80)))
            continue
        out["fetched"] += 1
        if pg.get("blocked") or not 0 < int(pg.get("status") or 0) < 400:
            out["notes"].append("%s was not read (%s)" % (o["url"], "; ".join(pg.get("issues") or ["no answer"])[:100]))
            continue
        title = _norm(pg.get("title") or o.get("title"))
        if rival:
            out["rivals"].append({"url": o["url"], "title": title, "h2": [_norm(h) for h in pg.get("h2") or []][:12],
                                  "h3": [_norm(h) for h in pg.get("h3") or []][:8]})
        if authority and len(out["sources"]) < max(sources, 0):
            text = _norm(pg.get("body_text") or " ".join(pg.get("paragraphs") or []) or pg.get("text") or "")
            if len(text.split()) >= 60:
                n += 1
                out["sources"].append({"id": "S%d" % n, "url": o["url"], "title": title, "text": text[:SOURCE_CHARS]})
    if not out["sources"]:
        out["notes"].append("no government or court page in the results to take a local fact from, so local facts are "
                            "[Fact needed] slots for a person")
    return _research_cost(out, dfs, serp, dfs_before, paid_before)


def _research_cost(out: dict, dfs, serp, dfs_before: float, paid_before: int) -> dict:
    dfs_usd = max(0.0, float(getattr(dfs, "spent", 0.0) or 0.0) - dfs_before) if dfs is not None else 0.0
    paid = max(0, int(getattr(serp, "paid", 0) or 0) - paid_before) if serp is not None else 0
    out["searches"] = paid
    out["dfs_usd"] = round(dfs_usd, 5)
    out["serp_usd"] = round(paid * float(getattr(serp, "usd", 0.0) or 0.0), 5) if serp is not None else 0.0
    out["usd"] = round(out["dfs_usd"] + out["serp_usd"], 5)
    return out


# ---------------------------------------------------------------------- the page this post links to
SELL_WORDS = frozenset(("sell", "sale", "sold", "house", "home", "property", "buy", "buyer", "cash", "offer", "fast",
                        "quick", "quickly", "real", "estate", "market", "price", "worth", "value"))


def money_page(topic: dict, pages, profile: dict, *, cta_url: str = "", keyword_map=None) -> dict | None:
    """The service or situation page a post on this topic links to: the site's seller page (not a post, the blog
    index, the offer page, about, contact or a legal page) whose title, heading and address share the most of the
    topic's own words (every seller page says sell and house, so those words do not count); the home page when
    none shares any, which is where a general topic belongs. {"url", "title", "phrases"} or None without a crawl."""
    want = set(key_words(" ".join([topic.get("keyword") or "", topic.get("title") or "",
                                   avatars.name_of(topic.get("avatar") or "") if topic.get("avatar") in avatars.ORDER else ""]),
                         profile)) - SELL_WORDS
    cta_key = siteaudit.url_key(cta_url) if cta_url else ""
    best, home = None, None
    rank = {"situation": 0, "service": 1, "area": 2, "post": 3, "home": 4}
    for pg in pages or []:
        u = str(pg.get("url") or "")
        try:
            ok = 0 < int(pg.get("status") or 0) < 400
        except (TypeError, ValueError):
            ok = False
        if not u or not ok:
            continue
        path = onpage.path_of(u)
        if onpage.POST_PATH.search(path) or re.match(r"^/(blog|news|articles?|posts?)/?$", path):
            continue
        if cta_key and siteaudit.url_key(u) == cta_key:
            continue
        kind = onpage.page_type(pg, profile)
        if kind in ("about", "contact", "other"):
            continue
        h1 = onpage.h1s_of(pg)
        title = h1[0] if h1 else onpage.title_of(pg)
        if path.rstrip("/") == "":
            home = home or {"url": u, "title": title, "page": pg}
            continue
        have = set(key_words(" ".join([title, onpage.title_of(pg), _slug_words(u)]), profile))
        score = sum(1 for w in want if _hit(w, have))
        if score and (best is None or (score, -rank.get(kind, 5)) > (best[0], -rank.get(best[1], 5))):
            best = (score, kind, {"url": u, "title": title, "page": pg})
    pick = best[2] if best else home
    if not pick:
        return None
    phrases = linkgraph.phrases_for(pick["page"], list(keyword_map or []), profile) or [pick["title"]]
    return {"url": pick["url"], "title": pick["title"], "phrases": phrases[:4], "page": pick["page"]}


def phrases_to(topic: dict, title: str, profile: dict | None = None) -> list[str]:
    """The words an existing post may link to the new one on: the title's lead, the main search and the question,
    each cut to its topic words (no place, no question word) so it is short enough to be an anchor (2 to 6 words)."""
    out: list[str] = []
    for raw in (title, topic.get("keyword"), topic.get("question")):
        text = _norm(raw)
        if not text:
            continue
        lead = ([s for s in onpage.SEP_RX.split(text) if s.strip()] or [text])[0].strip().rstrip("?.!")
        words = [w for w in lead.split() if w.lower().strip("'?,.") not in QWORDS]
        places = _place_words(profile)
        while words and words[-1].lower().strip(",.") in places | {"in", "near", "of", "for", "my", "a", "the"}:
            words.pop()
        while words and words[0].lower() in GENERIC | {"a", "the", "my", "your"}:
            words.pop(0)
        cand = " ".join(words)
        n = len(cand.split())
        if linkgraph.ANCHOR_MIN <= n <= linkgraph.ANCHOR_MAX and cand.lower() not in [o.lower() for o in out]:
            out.append(cand)
    return out[:linkgraph.MAX_PHRASES]


# ---------------------------------------------------------------------- Markdown, read the way the checks need it
def _cells(row: str) -> list[str]:
    r = row.strip()
    if r.startswith("|"):
        r = r[1:]
    if r.endswith("|"):
        r = r[:-1]
    return [c.strip() for c in r.split("|")]


def blocks(md: str) -> list[dict]:
    """The body as blocks: h1 to h6, p (a paragraph), li (a list item; ordered or not), table (its rows), html."""
    lines = str(md or "").replace("\r\n", "\n").split("\n")
    out: list[dict] = []
    para: list[str] = []

    def flush() -> None:
        if para:
            out.append({"type": "p", "text": " ".join(para).strip()})
            para.clear()

    i = 0
    while i < len(lines):
        st = lines[i].strip()
        if not st:
            flush()
            i += 1
            continue
        m = HEADING.match(st)
        if m:
            flush()
            out.append({"type": "h%d" % len(m.group(1)), "text": m.group(2).strip()})
            i += 1
            continue
        if "|" in st and i + 1 < len(lines) and TABLE_SEP.match(lines[i + 1].strip()):
            flush()
            rows = [_cells(st)]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_cells(lines[i]))
                i += 1
            out.append({"type": "table", "rows": rows, "text": "\n".join(" | ".join(r) for r in rows)})
            continue
        m = LIST_ITEM.match(st)
        if m:
            flush()
            out.append({"type": "li", "text": m.group(2).strip(), "ordered": m.group(1)[0].isdigit()})
            i += 1
            continue
        if st.startswith("<") and st.endswith(">"):
            flush()
            out.append({"type": "html", "text": st})
            i += 1
            continue
        para.append(st)
        i += 1
    flush()
    return out


def visible(text: str) -> str:
    """What a reader reads: slots, link addresses, HTML tags and emphasis marks taken out."""
    s = STORY_SLOT.sub(" ", str(text or ""))
    s = FACT_SLOT.sub(" ", s)
    s = LINK_MD.sub(r"\1", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = s.replace("**", "").replace("__", "").replace("`", "")
    s = re.sub(r"(?<![A-Za-z0-9])\*(?=\S)|(?<=\S)\*(?![A-Za-z0-9])", "", s)
    return " ".join(s.split())


def prose(md: str) -> list[str]:
    """The paragraphs and list items a reader reads, visible text only."""
    return [v for v in (visible(b["text"]) for b in blocks(md) if b["type"] in ("p", "li")) if v]


def word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", visible(text)))


def syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", str(word or "").lower())
    if not w:
        return 0
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    return max(1, len(re.findall(r"[aeiouy]{1,2}", w)))


def grade(lines) -> float:
    """Flesch-Kincaid grade of the reader's text: 0.39 x words a sentence + 11.8 x syllables a word - 15.59. Each
    paragraph or list item ends a sentence even without a period. 0 for no text."""
    sentences = words = syl = 0
    for line in ([lines] if isinstance(lines, str) else lines or []):
        for s in re.split(r"(?<=[.!?])\s+", str(line or "").strip()):
            ws = re.findall(r"[A-Za-z][A-Za-z']*", s)
            if not ws:
                continue
            sentences += 1
            words += len(ws)
            syl += sum(syllables(w) for w in ws)
    if not words or not sentences:
        return 0.0
    return round(0.39 * words / sentences + 11.8 * syl / words - 15.59, 1)


def md_links(md: str) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(2)) for m in LINK_MD.finditer(str(md or ""))]


def split_sources(body: str) -> tuple[str, str]:
    """(the article, its Sources section) split at the Sources heading."""
    lines = str(body or "").split("\n")
    for i, ln in enumerate(lines):
        m = HEADING.match(ln.strip())
        if m and SOURCES_HEAD.match(m.group(2).strip()):
            return "\n".join(lines[:i]).rstrip(), "\n".join(lines[i:]).strip()
    return str(body or "").rstrip(), ""


def sources_of(sources_md: str) -> list[dict]:
    out = []
    for text, url in md_links(sources_md):
        out.append({"title": _norm(text), "url": url})
    for m in re.finditer(r"(?<!\()https?://[^\s)\]]+", STORY_SLOT.sub("", LINK_MD.sub("", sources_md or ""))):
        out.append({"title": "", "url": m.group(0).rstrip(".,")})
    return out


# ---------------------------------------------------------------------- the prompts
NUMBER_RULES = """- Numbers: write a number (in digits or in words: an amount, days, a percent, a year, a dollar figure, a law's
  number) only when a source page below, the business facts or the notes give that number. Never count things in the
  text ("three steps", "five ways"): just list them.
- Local facts (a court, an office, a deadline, a law, a fee, a form): state one only when a source page below says it,
  and list that page under Sources. Otherwise write a visible slot for a person in exactly this form:
  [Fact needed: what to look up and where]
- Stories: never invent an anecdote, a client, a family, a seller, a review, a quote or a result. Where a real story
  would help, write a visible slot for the owner in exactly this form: [Story: what the owner should write here]
- Reading level: grade 7 or lower. Short sentences (about 12 words on average, none over 25) and everyday words.
  Explain any legal or money word in plain words the first time you use it.
- Never write the words guarantee, guaranteed, promise or promised, not even to say something is not one.
- A People Also Ask question that holds a number, or names a rule, a law, a fee or a figure: skip it unless a source
  page below answers it.
- Never name another company, a website, an author, a channel or a competitor."""

BLOG_SYSTEM = """You write complete blog posts for a local home buyer's website, for homeowners thinking about selling a
house. Your post answers the reader's question better than the pages that rank for it today, using only the facts you
are given.

Write the post in exactly this shape and nothing else:

TITLE: the title, holding every word of the main search in a natural order, the place included (aim for at most 60
characters, but every word of the main search comes first)
META: the meta description, 120 to 155 characters, holding the main search words
SLUG: the URL slug: lowercase words joined by hyphens, at most 60 characters, the main search words
---
The opening paragraph (2 to 4 sentences): it answers the main question plainly and uses the main search words once,
naturally, inside the first 100 words.

## A question a homeowner asks?
The first sentence answers the question directly. Then explain in short paragraphs or a short list.

(Write 5 to 7 of these question sections, no more: pick the questions that matter most to this reader, and put the
other questions in the FAQ or leave them out. Exactly one section holds one comparison table: a Markdown table with a
header row and 3 to 6 rows, plain words in the cells.)

## Frequently asked questions
### A question?
A short answer of 1 to 3 sentences.
(3 to 5 questions)

## A short heading for the close (not a question)
2 or 3 sentences, then one sentence in the first person ("I", "my") that leads to the button, then this line exactly:
[[CTA]]

## Sources
- [Page title](URL) for each source page below that the post uses, or the single line "None".

Rules:
- Length: {lo} to {hi} words before the Sources list (aim for about {mid}).
- Sections: 5 to 7 question sections before the FAQ, never more, each about 180 to 250 words; a question that needs
  only a short answer goes in the FAQ instead.
- Every body heading is a question a homeowner asks, except the FAQ heading, the close and Sources, and the first
  sentence under each question answers it.
{number_rules}
- The business: say only what the business facts say about it. No superlatives (best, fastest, highest, top), no
  promise about a price or a date, and never offer to stop or delay a foreclosure.
- Links: link exactly once, inside a body paragraph, to this page on the business's site: {money_url} ({money_title}),
  using 2 to 6 plain words from your own sentence that describe that page. Link nowhere else in the body; the [[CTA]]
  line and the Sources list are the only other links.
- No H1 heading (the title is the H1), no emoji, no ALL CAPS, no exclamation marks in headings.
- Speak to the reader as "you" about the house. Never say or imply the reader is in a hard situation (behind on
  payments, facing foreclosure, grieving, divorcing); describe situations and options in neutral words.{eho}"""

CONTRIBUTOR_SYSTEM = """You write a complete guest article for another website's readers. It is a genuinely useful,
practical guide on its own, not an advertisement.

Write it in exactly this shape and nothing else:

TITLE: the title, at most 70 characters
---
An opening paragraph, then 3 to 6 sections with ## headings (a question a reader asks works well), at most one table,
and a short closing paragraph with a practical next step for the reader (never a pitch).

## Sources
- [Page title](URL) for each source page below that the article uses, or the single line "None".

Rules:
- Length: {lo} to {hi} words before the Sources list (aim for about {mid}).
- No pitch: never name {business} or any company, never say you buy houses, never ask the reader to call, text,
  email, visit or contact anyone, and never write a link, a URL, a website, an email address, a phone number, a price
  or a dollar figure in the article. The host adds the author line.
{number_rules}
- Follow the host's guidelines below on length, style and headings, except where they would break a rule above."""

RETRY = ("\n\nYour last draft broke these rules. Write the whole {what} again, in the same shape, fixing every one of "
         "them:\n- {problems}\n\nYour last draft:\n{draft}")


def _avatar_note(aid: str) -> str:
    if aid not in avatars.ORDER:
        return ""
    a = avatars.get(aid)
    return "%s: %s They want: %s They worry about: %s" % (a.get("name"), a.get("situation"), a.get("wants"),
                                                          a.get("worries"))


def _bank_notes(topic: dict, place: str, profile: dict) -> list[str]:
    t = content.BY_ID.get(topic.get("topic_id") or "")
    if not t:
        return []
    pl = content.places_of(profile or {})
    county = place if place.lower().endswith("county") else (pl["counties"][0] if len(pl["counties"]) == 1 else "the county")
    fill = {"place": place, "county": county, "state_name": pl["state_name"] or "the state"}

    def f(s: str) -> str:
        for k, v in fill.items():
            s = s.replace("{%s}" % k, v)
        return s
    out = ["A good post on '%s' covers: %s." % (t["subject"].lower(), "; ".join(f(h) for h, _ in t.get("steps") or []))]
    for fact, where in t.get("local") or []:
        out.append("Local fact to find (a source page below, else a [Fact needed] slot): %s (where: %s)" % (f(fact), f(where)))
    for q, _a in (t.get("objections") or [])[:3]:
        out.append("A question sellers ask: %s" % f(q))
    return out


def _research_block(res: dict) -> str:
    out = []
    if res.get("paa"):
        out.append("Questions people ask about this search (answer the best of them as sections or in the FAQ):")
        out += ["- %s" % _norm(p["question"]) for p in res["paa"][:8]]
    if res.get("rivals"):
        out.append("\nWhat the top-ranking pages cover (their headings only: cover the same ground better, in your own "
                   "words; never copy them and never name them):")
        for i, r in enumerate(res["rivals"], 1):
            heads = [h for h in (r.get("h2") or []) + (r.get("h3") or []) if h][:14]
            out.append("- page %d: %s" % (i, "; ".join(heads) or "(no headings)"))
    if res.get("hidden"):
        out.append("\nOther top results, titles only (Google hid their pages; cover what they promise in your own words "
                   "and never name them):")
        out += ["- %s" % _clip(h.get("title") or "(no title)", 120) for h in res["hidden"][:5]]
    if res.get("sources"):
        out.append("\nSource pages you may state facts from (list the ones you use under Sources):")
        for s in res["sources"]:
            out.append("[%s] %s, %s\n%s" % (s["id"], s.get("title") or "untitled", s["url"], s.get("text") or ""))
    else:
        out.append("\nSource pages: none. Every local fact is a [Fact needed] slot, and the Sources list is \"None\".")
    if res.get("notes"):
        out.append("\nResearch notes: %s." % "; ".join(res["notes"][:3]))
    return "\n".join(out)


def need_words(keyword: str) -> list[str]:
    """The words of the main search the title, slug and first 100 words must each hold, in order, once each: exactly
    what videoblog.has_keyword tests (every content word, any form)."""
    out, seen = [], set()
    for w in videoblog._words(str(keyword or "").lower()):
        st = videoblog._stem(w)
        if w in videoblog.STOP or len(w) < 2 or st in seen:
            continue
        seen.add(st)
        out.append(w)
    return out


def ask_band(words: tuple) -> tuple[int, int]:
    """The length the prompt asks for: a little inside the band the check holds the article to, because a first draft
    lands right at the floor it is given (two measured first drafts on a live business profile came back at 1,122 and 1,199
    words against a 1,200 floor, and each bought a full rewrite)."""
    lo, hi = int(words[0]), int(words[1])
    span = max(0, hi - lo)
    return lo + int(round(span * 0.25 / 50.0)) * 50, hi - int(round(span * 0.05 / 50.0)) * 50


def blog_prompt(topic: dict, profile: dict, res: dict, *, money: dict | None, words: tuple, facts: list[str],
                given: list[str], story: str, eho: bool = False) -> tuple[str, str]:
    lo, hi = ask_band(words)
    system = drafts.HOUSE + drafts.brief_block("post") + "\n\n" + BLOG_SYSTEM.format(
        lo="{:,}".format(lo), hi="{:,}".format(hi), mid="{:,}".format(int((lo + hi) / 2 / 50) * 50),
        number_rules=NUMBER_RULES, money_url=(money or {}).get("url") or "(none)",
        money_title=(money or {}).get("title") or "the business's main page",
        eho="\n- End the close with the line: Equal Housing Opportunity." if eho else "")
    b = (profile.get("business") or {})
    user = ["Main search: %s" % topic["keyword"]]
    need = need_words(topic["keyword"])
    if len(need) > 1:
        user.append("The title, the slug and the first 100 words must each hold every one of these words of the main "
                    "search (another form of a word counts: sell or selling, house or houses): %s" % ", ".join(need))
    user += ["The question to answer: %s" % (topic.get("question") or topic.get("title") or topic["keyword"]),
             "Why this post: %s" % topic.get("why", ""),
             "Place: %s (%s)" % (topic.get("place") or "", content.places_of(profile)["state_name"] or ""),
             "Business: %s" % (b.get("name") or "the business")]
    if topic.get("title"):
        user.append("A working title (improve it if you can): %s" % topic["title"])
    note = _avatar_note(topic.get("avatar") or "")
    if note:
        user.append("The seller this is for (never say the reader is in this situation): %s" % note)
    if money and money.get("phrases"):
        user.append("What the page to link to is about (put the link on words that read naturally in your own "
                    "sentence; never paste these as a phrase): %s" % "; ".join(money["phrases"][:3]))
    user.append("\nBusiness facts (state only these about the business):\n%s" % ("\n".join("- %s" % f for f in facts) or "- none"))
    if given:
        user.append("\nFacts a person gave for this post (you may state them):\n%s" % "\n".join("- %s" % f for f in given))
    user.append("\nThe owner's real story to use: %s" % (story if story else "none given, so any story is a [Story] slot"))
    bank = _bank_notes(topic, topic.get("place") or "", profile)
    if bank:
        user.append("\nNotes from the topic bank:\n%s" % "\n".join("- %s" % x for x in bank))
    user.append("\n" + _research_block(res))
    return system, "\n".join(user)


def contributor_prompt(topic: dict, profile: dict, res: dict, *, host: str, guidelines: str, words: tuple,
                       given: list[str], story: str) -> tuple[str, str]:
    lo, hi = ask_band(words)
    b = (profile.get("business") or {})
    system = drafts.HOUSE + "\n\n" + CONTRIBUTOR_SYSTEM.format(
        lo="{:,}".format(lo), hi="{:,}".format(hi), mid="{:,}".format(int((lo + hi) / 2 / 50) * 50),
        business=b.get("name") or "the business", number_rules=NUMBER_RULES)
    user = ["The host site: %s" % host,
            "The article: %s" % (topic.get("title") or topic.get("question") or topic["keyword"]),
            "Its readers live in or near: %s" % (topic.get("place") or "")]
    if given:
        user.append("\nFacts a person gave for this article (you may state them):\n%s" % "\n".join("- %s" % f for f in given))
    user.append("\nA real story to use: %s" % (story if story else "none given, so any story is a [Story] slot"))
    if _norm(guidelines):
        user.append("\nThe host's guidelines:\n%s" % _clip(guidelines, 2500))
    bank = _bank_notes(topic, topic.get("place") or "", profile)
    if bank:
        user.append("\nNotes from the topic bank:\n%s" % "\n".join("- %s" % x for x in bank))
    user.append("\n" + _research_block(res))
    return system, "\n".join(user)


# ---------------------------------------------------------------------- the model's answer
def parse(raw: str) -> dict:
    """{"title", "meta", "slug", "body" (the article without Sources), "sources_md", "sources" ([{title, url}])}."""
    text = str(raw or "").replace("\r\n", "\n").strip()
    text = re.sub(r"^```[a-zA-Z]*\s*\n", "", text)
    text = re.sub(r"\n```\s*$", "", text)
    head, body = "", text
    m = re.search(r"(?m)^\s*-{3,}\s*$", text)
    if m and re.search(r"(?im)^\s*(TITLE|META|SLUG)\s*:", text[:m.start()]):
        head, body = text[:m.start()], text[m.end():]
    elif re.match(r"(?is)^\s*TITLE\s*:", text):
        lines = text.split("\n")
        k = 0
        while k < len(lines) and re.match(r"(?i)^\s*(TITLE|META|SLUG)\s*:", lines[k]):
            k += 1
        head, body = "\n".join(lines[:k]), "\n".join(lines[k:])
    fields = {k.lower(): v.strip() for k, v in re.findall(r"(?im)^\s*(TITLE|META|SLUG)\s*:\s*(.+?)\s*$", head)}
    title = fields.get("title", "")
    if not title:
        h1 = re.search(r"(?m)^#\s+(.+?)\s*$", body)
        title = h1.group(1) if h1 else ""
    main, src = split_sources(body)
    return {"title": _norm(title).strip("\"'*"), "meta": _norm(fields.get("meta", "")).strip("\"'"),
            "slug": _norm(fields.get("slug", "")).strip("\"'/"), "body": main.strip(), "sources_md": src,
            "sources": sources_of(src)}


def _dashless(text: str) -> str:
    return "\n".join(re.sub(r"[ \t]{2,}", " ", textrules.strip_dashes(ln)).rstrip() for ln in str(text or "").split("\n"))


def _place_link(body: str, money: dict, post_url: str) -> tuple[str, str]:
    """A link to the money page placed by the internal link rules (linkgraph.suggest_links_to) in the post's own
    words: (new body, the anchor) or (body, '') when no paragraph says the page's words."""
    paras = [b["text"] for b in blocks(body) if b["type"] == "p"]
    page = {"url": post_url or "https://example.invalid/new-post/", "status": 200, "paragraphs": paras,
            "paragraph_links": [[u for _t, u in md_links(p)] for p in paras], "internal": []}
    got = linkgraph.suggest_links_to(money["url"], money.get("phrases") or [money.get("title") or ""], [page], max_links=1)
    if not got:
        return body, ""
    anchor = got[0]["anchor"]
    for p in paras:
        if anchor in p and "[%s]" % anchor not in p:
            new_p = p.replace(anchor, "[%s](%s)" % (anchor, money["url"]), 1)
            return body.replace(p, new_p, 1), anchor
    return body, ""


def tidy(art: dict, *, kind: str, keyword: str = "", cta_md: str = "", money: dict | None = None, post_url: str = "",
         eho: bool = False) -> tuple[dict, list[str]]:
    """The free cleanup before the checks (as inbound/drafts.py does for every draft): dashes out, no H1 in the body,
    a slug of plain words holding the main search, the button line in place, and a link to the money page placed by
    the internal link rules when the model left it out. Returns (article, what the code changed)."""
    notes: list[str] = []
    a = dict(art)
    for k in ("title", "meta"):
        a[k] = _norm(textrules.strip_dashes(a.get(k) or ""))
    body = _dashless(a.get("body") or "")
    if re.search(r"(?m)^#\s+\S", body):
        body = re.sub(r"(?m)^#\s+.*\n?", "", body).strip()
        notes.append("an H1 heading in the body was taken out (the title is the H1)")
    if kind == "blog":
        slug = clip_slug(a.get("slug") or "")
        if not slug or (keyword and not videoblog.has_keyword(slug.replace("-", " "), keyword)):
            slug = videoblog.slug_of(keyword or a.get("title") or "post")
            notes.append("the slug was set from the main search")
        a["slug"] = slug
        n = body.count(CTA_MARK)
        if cta_md:
            if n == 0 and cta_md not in body:
                body = body.rstrip() + "\n\n" + cta_md
                notes.append("the button line was added at the end of the close")
            body = body.replace(CTA_MARK, cta_md)
        if money and money.get("url") and not any(siteaudit.url_key(u) == siteaudit.url_key(money["url"])
                                                  for _t, u in md_links(body)):
            body2, anchor = _place_link(body, money, post_url)
            if anchor:
                body = body2
                notes.append("the link to %s was placed by the internal link rules on the words '%s'" % (
                    money["url"], anchor))
        if eho and not compliance.EHO.search(body):
            body = body.rstrip() + "\n\nEqual Housing Opportunity."
            notes.append("the Equal Housing Opportunity line was added (the site's own pages carry it)")
    else:
        a["slug"] = clip_slug(a.get("slug") or a.get("title") or "article") or "article"
        body = body.replace(CTA_MARK, "").rstrip()
    a["body"] = body
    return a, notes


# ---------------------------------------------------------------------- the checks
def ungrounded(ground, line: str) -> list[str]:
    """What a line states that nothing given says (videoblog's Ground.missing), minus a known place it misread with
    the sentence's first word in front: its county match keeps any capital word before the name, so 'Whether Knox
    County is home' read as a place called 'Whether Knox County' and sent a real run's first draft back."""
    out = []
    for x in ground.missing(line):
        w = str(x).split()
        if len(w) >= 3 and w[-1].lower() in ("county", "parish") and any(
                ground.has_place(" ".join(w[i:])) for i in range(1, len(w) - 1)):
            continue
        out.append(x)
    return out

def check_context(kind: str, topic: dict, profile: dict, res: dict, *, money: dict | None = None, cta_url: str = "",
                  given=(), story: str = "", words: tuple | None = None, others: dict | None = None,
                  host: str = "", facts_lines=(), details: str = "") -> dict:
    """Everything the checks hold an article to, read once."""
    b = profile.get("business") or {}
    business_text = " . ".join([videoblog.profile_ground(profile)] + [str(f) for f in facts_lines or []])
    srcs = list(res.get("sources") or [])
    ground_text = " . ".join([business_text, topic.get("keyword") or "", topic.get("question") or "",
                              topic.get("title") or "", topic.get("place") or "", story or "", details or ""]
                             + [str(g) for g in given or []]
                             + ["%s %s" % (s.get("title") or "", s.get("text") or "") for s in srcs])
    runs: dict[str, set] = {}
    for s in srcs:
        w = re.findall(r"[a-z0-9']+", (s.get("text") or "").lower())
        runs[s["url"]] = {hash(" ".join(w[i:i + COPY_RUN])) for i in range(max(0, len(w) - COPY_RUN + 1))}
    return {"kind": kind, "keyword": topic.get("keyword") or "", "profile": profile,
            "ground": videoblog.Ground(ground_text), "ground_low": ground_text.lower(),
            "business": videoblog.Ground(business_text), "business_low": business_text.lower(),
            "facts": content.facts_of(profile), "words": words or (BLOG_WORDS if kind == "blog" else CONTRIBUTOR_WORDS),
            "money_url": (money or {}).get("url") or "", "cta_url": cta_url, "own_host": _host(b.get("site") or ""),
            "sources": {siteaudit.url_key(s["url"]): s for s in srcs}, "copy_runs": runs, "others": others or {},
            "places": [x for x in onpage_places(profile)], "story": story or "", "name": _norm(b.get("name")),
            "host": host}


def onpage_places(profile: dict) -> list[str]:
    pl = content.places_of(profile or {})
    return [x for x in pl["counties"] + pl["cities"] + pl["neighborhoods"] + [pl["state_name"]] if x]


def siblings(text: str, others: dict, places: list[str]) -> list[dict]:
    """The posts and drafts this text is not at least half different from (5-word shingles with places and numbers
    masked): the share of shared shingles, or of the shorter text's shingles found in the other, whichever is
    larger. Most alike first."""
    mine = pagecheck.shingles(pagecheck.masked(visible(text), places))
    out = []
    for label, other in (others or {}).items():
        theirs = pagecheck.shingles(pagecheck.masked(visible(other), places))
        if not mine or not theirs:
            continue
        shared = len(mine & theirs)
        sim = max(shared / float(len(mine | theirs)), shared / float(min(len(mine), len(theirs))))
        if sim >= SIBLING:
            out.append({"label": label, "similarity": round(sim, 3)})
    return sorted(out, key=lambda d: -d["similarity"])


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", _norm(text)) if s.strip()]


def check(art: dict, ctx: dict) -> dict:
    """Every code check for one article: {"block": [problems that keep it from shipping], "warn": [for a person],
    "stats": {words, grade, questions, tables, density, links, slots}}."""
    block: list[str] = []
    warn: list[str] = []
    kind = ctx["kind"]
    title, meta, body = art.get("title") or "", art.get("meta") or "", art.get("body") or ""
    bl = blocks(body)
    lines = prose(body)
    reader = "\n".join([title, meta] + lines + [visible(b["text"]) for b in bl if b["type"][0] == "h"]
                       + [visible(b["text"]) for b in bl if b["type"] == "table"])
    every = "\n".join([title, meta, body])
    if textrules.has_dash(every) or chr(0x2026) in every:
        block.append("it uses an em or en dash (or an ellipsis character): use a comma, a colon, a period or parentheses")
    seen: set[str] = set()
    for f in content.page_findings(reader, facts=ctx["facts"]):
        if f.rule in ("PAGE-EHO",) or str(f) in seen:
            continue
        seen.add(str(f))
        (block if f.severity == compliance.BLOCK else warn).append(str(f))
    m = videoblog.GUARANTEE.search(reader)
    if m:
        block.append("BLOCK GUARANTEE: a guaranteed price or timeline ('%s')" % m.group(0)[:60])
    if avatars.AVOID_PROBATE.search(reader):
        block.append("BLOCK AVOID-PROBATE: it says a sale avoids or skips probate")
    if not title:
        block.append("it has no title")
    n_words = word_count("\n".join(lines + [b["text"] for b in bl if b["type"][0] == "h" or b["type"] == "table"]))
    lo, hi = ctx["words"]
    if not lo <= n_words <= hi:
        block.append("it is %s words before the Sources list; it needs %s to %s" % (
            "{:,}".format(n_words), "{:,}".format(lo), "{:,}".format(hi)))
    g = grade(lines)
    if g > GRADE_MAX:
        long_ones = sorted((s for ln in lines for s in _sentences(ln)), key=lambda s: -len(s.split()))[:2]
        block.append("it reads at grade %.1f (the cap is %.0f): use shorter sentences and plainer words (the longest: %s)"
                     % (g, GRADE_MAX, "; ".join("'%s'" % _clip(s, 80) for s in long_ones)))
    tables = sum(1 for b in bl if b["type"] == "table")
    heads = [(b["type"], visible(b["text"])) for b in bl if b["type"] in ("h2", "h3")]
    qheads = [h for t, h in heads if t == "h2" and h.endswith("?")]
    # every number, law and place grounded; every court or office named by a source; no anecdote nobody gave
    shown = 0
    for line in [title, meta] + lines + [visible(b["text"]) for b in bl if b["type"][0] == "h" or b["type"] == "table"]:
        miss = ungrounded(ctx["ground"], line)
        if miss and shown < 6:
            block.append("it states %s, which no source page, the brief or the notes give: '%s' (state it from a source "
                         "or write [Fact needed: ...])" % (", ".join(miss[:3]), _clip(line, 110)))
            shown += 1
    for m in OFFICE.finditer(reader):
        if m.group(1).lower() not in ctx["ground_low"]:
            block.append("it names a local office no source page names: '%s' (cite a source page or write "
                         "[Fact needed: ...])" % m.group(1))
            break
    story_words = set(key_words(ctx.get("story") or ""))
    for s in (x for ln in lines for x in _sentences(ln)):
        if ANECDOTE.search(s) or videoblog.TESTIMONIAL.search(s):
            mine = set(key_words(s))
            if story_words and mine and len(mine & story_words) / float(len(mine)) >= 0.5:
                continue
            block.append("it tells a story nobody gave: '%s' (write [Story: what the owner should tell] instead)" % _clip(s, 100))
            break
    # claims about the business: a number, a claim word or a superlative in a sentence about it must be in the brief
    # or the profile (a law or a place there is held by the grounding check above, against the sources too)
    name_low = (ctx.get("name") or "").lower()
    for s in (x for ln in lines + [title, meta] for x in _sentences(ln)):
        if not (WE.search(s) or (name_low and name_low in s.lower())):
            continue
        miss = [x for x in ctx["business"].missing(s) if re.match(r"^\d", x) or re.match(r"^[a-z]+ [a-z]+$", x)]
        word = next((w.group(0) for w in CLAIM.finditer(s) if not w.group(0)[0].isdigit()
                     and w.group(0).lower() not in ctx["business_low"]), "")
        sup = brief_mod.SUPERLATIVE.search(s)
        if sup and sup.group(0).lower() in ctx["business_low"]:
            sup = None
        if miss or word or sup:
            block.append("it claims something about the business the brief does not hold: '%s'" % _clip(s, 110))
            break
    # copied words
    if ctx.get("copy_runs"):
        w = re.findall(r"[a-z0-9']+", "\n".join(lines).lower())
        mine = {hash(" ".join(w[i:i + COPY_RUN])) for i in range(max(0, len(w) - COPY_RUN + 1))}
        for url, runs in ctx["copy_runs"].items():
            if mine & runs:
                block.append("it copies %d or more words in a row from %s: say it in your own words" % (COPY_RUN, url))
                break
    # sources: only the pages read
    for s in art.get("sources") or []:
        if siteaudit.url_key(s["url"]) not in ctx["sources"]:
            block.append("it cites %s, which is not one of the source pages read" % s["url"])
            break
    links_in = md_links(body)
    if kind == "blog":
        if len(qheads) < MIN_QUESTIONS:
            block.append("it has %d question heading%s; it needs at least %d" % (
                len(qheads), "" if len(qheads) == 1 else "s", MIN_QUESTIONS))
        elif len(qheads) > 8:
            warn.append("it has %d question sections (the shape asks for 5 to 7): a person may merge the thinnest"
                        % len(qheads))
        for i, b in enumerate(bl):
            if b["type"] not in ("h2", "h3") or not visible(b["text"]).endswith("?"):
                continue
            nxt = bl[i + 1] if i + 1 < len(bl) else None
            if nxt is None or nxt["type"] not in ("p", "li"):
                block.append("the question '%s' has no answer under it" % _clip(visible(b["text"]), 80))
                break
            first = (_sentences(visible(nxt["text"])) or [""])[0]
            if first.endswith("?") or len(first.split()) > ANSWER_WORDS:
                block.append("the first sentence under '%s' does not answer it plainly (answer it in one sentence of "
                             "under %d words)" % (_clip(visible(b["text"]), 70), ANSWER_WORDS))
                break
        if tables != 1:
            block.append("it has %d tables; a post carries exactly one comparison table" % tables)
        faq_i = next((i for i, b in enumerate(bl) if b["type"] == "h2" and FAQ_HEAD.match(visible(b["text"]))), None)
        faq_q = 0
        if faq_i is not None:
            for b in bl[faq_i + 1:]:
                if b["type"] == "h2":
                    break
                if b["type"] == "h3" and visible(b["text"]).endswith("?"):
                    faq_q += 1
        if faq_q < 2:
            block.append("it has no FAQ (a Frequently asked questions section with at least two questions)")
        kw = ctx["keyword"]
        if kw:
            if not videoblog.has_keyword(title, kw):
                block.append("the title does not hold the main search '%s'" % kw)
            first100 = " ".join(" ".join(lines).split()[:100])
            if not videoblog.has_keyword(first100, kw):
                block.append("the first 100 words do not hold the main search '%s'" % kw)
            if not videoblog.has_keyword(str(art.get("slug") or "").replace("-", " "), kw):
                block.append("the slug does not hold the main search '%s'" % kw)
            d = videoblog.density("\n".join(lines), kw)
            if d > DENSITY_MAX:
                block.append("it repeats the main search too often (%.1f%% of the words; the cap is %.0f%%)" % (
                    d * 100, DENSITY_MAX * 100))
        own = ctx["own_host"]
        cta_key = siteaudit.url_key(ctx["cta_url"]).split("?")[0] if ctx.get("cta_url") else ""
        outside = [u for _t, u in links_in if _host(u) and own and _host(u) != own]
        if outside:
            block.append("it links to an outside page from the body (%s): cite it under Sources instead" % outside[0])
        if ctx.get("money_url") and not any(siteaudit.url_key(u) == siteaudit.url_key(ctx["money_url"]) for _t, u in links_in):
            block.append("it does not link to %s from a body paragraph" % ctx["money_url"])
        if cta_key:
            ctas = [(t, u) for t, u in links_in if siteaudit.url_key(u).split("?")[0] == cta_key]
            if len(ctas) != 1:
                block.append("it carries %d calls to action; a post ends with exactly one" % len(ctas))
            elif not FIRST_PERSON.search(ctas[0][0]):
                block.append("the call to action '%s' is not in the first person ('Get my offer')" % ctas[0][0])
        if len(title) > videoblog.TITLE_MAX:
            warn.append("the title is %d characters; Google shows about %d" % (len(title), videoblog.TITLE_MAX))
        if not 110 <= len(meta) <= videoblog.META_MAX + 5:
            warn.append("the meta description is %d characters (aim for 120 to 155)" % len(meta))
    else:
        if links_in or textrules.URL.search(reader):
            block.append("it carries a link or a web address in the article (a contributor article carries none; the "
                         "host adds the author line)")
        if textrules.EMAIL.search(reader) or textrules.PHONE.search(reader):
            block.append("it carries an email address or a phone number")
        nm = ctx.get("name") or ""
        if nm and re.search(r"\b%s\b" % re.escape(nm), reader, re.I):
            block.append("it names %s (a contributor article never names the business)" % nm)
        m = CONTRIB_PITCH.search(reader)
        if m:
            block.append("it pitches ('%s'): a contributor article is written for the host's readers, never to sell" % m.group(0))
        m = compliance.MONEY.search(reader)
        if m:
            block.append("it states a price or a dollar figure ('%s')" % m.group(0))
        if tables > 1:
            block.append("it has %d tables; at most one" % tables)
    sib = siblings(body, ctx.get("others") or {}, ctx.get("places") or [])
    if sib:
        block.append("it reads too much like %s (%.0f%% the same): improve that post instead" % (
            sib[0]["label"], sib[0]["similarity"] * 100))
    stats = {"words": n_words, "grade": g, "questions": len(qheads), "tables": tables,
             "density": round(videoblog.density("\n".join(lines), ctx["keyword"]), 4) if ctx["keyword"] else 0.0,
             "links": len(links_in), "story_slots": len(STORY_SLOT.findall(body)),
             "fact_slots": len(FACT_SLOT.findall(body)), "siblings": sib[:3]}
    return {"block": block, "warn": warn, "stats": stats}


# ---------------------------------------------------------------------- write: the model, the cleanup, the checks
def write(kind: str, topic: dict, profile: dict, res: dict, *, money: dict | None = None, cta_url: str = "",
          host: str = "", guidelines: str = "", given=(), story: str = "", facts_lines=(), others: dict | None = None,
          post_url: str = "", eho: bool = False, cap: float | None = None, details: str = "") -> dict:
    """The whole article from the model, cleaned and checked; a failing one is sent back once with its problems
    named, and one that still fails comes back needs_person with the list. {"ok", "article", "checks",
    "needs_person", "attempts", "usd", "notes", "model", "job", "problem"}."""
    if kind not in KINDS:
        raise ValueError("kind is blog or contributor")
    if not enabled():
        return {"ok": False, "problem": "drafting is off: no model key (ANTHROPIC_API_KEY), or INBOUND_DRAFTS=off",
                "usd": 0.0, "attempts": 0}
    words = BLOG_WORDS if kind == "blog" else guideline_band(guidelines)[:2]
    facts = list(facts_lines or [])
    given = [str(x) for x in given or [] if str(x or "").strip()]
    if kind == "blog":
        system, user = blog_prompt(topic, profile, res, money=money, words=words, facts=facts, given=given,
                                   story=story, eho=eho)
    else:
        system, user = contributor_prompt(topic, profile, res, host=host, guidelines=guidelines, words=words,
                                          given=given, story=story)
    ctx = check_context(kind, topic, profile, res, money=money, cta_url=cta_url, given=given, story=story, words=words,
                        others=others, host=host, facts_lines=facts, details=details)
    cta_md = "[%s](%s)" % (content.CTA_LABEL, cta_url) if (kind == "blog" and cta_url) else ""
    usd, attempts, notes = 0.0, 0, []
    art, chk, raw = None, None, ""
    first_problems: list[str] = []
    prompt = user
    for _attempt in (1, 2):
        est = estimate_call(system, prompt)
        if cap is not None and usd + est > cap + 1e-9:
            notes.append("the next model call (up to $%.2f) would pass this article's cap of $%.2f" % (est, cap))
            break
        try:
            raw, call_usd = _call(system, prompt)
        except Exception as exc:  # noqa: BLE001  (a model failure ends this article; nothing is invented)
            notes.append("the model call failed: %s" % _clip(str(exc), 140))
            break
        usd += call_usd
        attempts += 1
        parsed = parse(raw)
        if not parsed["body"]:
            chk = {"block": ["the model returned no article"], "warn": [], "stats": {}}
            art = art or {"title": "", "meta": "", "slug": "", "body": "", "sources": [], "sources_md": ""}
        else:
            art, tnotes = tidy(parsed, kind=kind, keyword=topic.get("keyword") or "", cta_md=cta_md, money=money,
                               post_url=post_url, eho=eho)
            chk = check(art, ctx)
            art["code_notes"] = tnotes
        if not chk["block"]:
            break
        if attempts == 1:
            first_problems = list(chk["block"][:12])
        prompt = user + RETRY.format(what="post" if kind == "blog" else "article",
                                     problems="\n- ".join(chk["block"][:12]), draft=raw[:24000] if raw else "(empty)")
    if art is None or not art.get("body"):
        return {"ok": False, "problem": "; ".join(notes) or "the model returned no article", "usd": round(usd, 5),
                "attempts": attempts, "notes": notes, "model": model_id(), "job": model_job()}
    return {"ok": True, "article": art, "checks": chk, "needs_person": bool(chk["block"]), "attempts": attempts,
            "usd": round(usd, 5), "notes": notes + list(art.get("code_notes") or []), "model": model_id(),
            "job": model_job(), "prompt_chars": len(system) + len(user),
            "first_problems": first_problems if attempts > 1 else []}


# ---------------------------------------------------------------------- the host's guidelines (contributor)
_N = r"(\d{1,2},\d{3}|\d{3,4})"
_TO = r"\s*(?:-|to|and|%s|%s)\s*" % (chr(0x2013), chr(0x2014))
NO_BIO = re.compile(r"\b(no (author )?bios?|no author (line|box|byline)|no self[- ]promotion|no promotional (content|links)|"
                    r"(do not|don'?t|does not|doesn'?t|never|will not|won'?t) (accept|allow|include|publish|run|add|"
                    r"permit) (an |any )?(author )?(bios?|bylines?|author (lines?|boxes|bios?)))\b", re.I)
NO_LINKS = re.compile(r"\b(no (links|backlinks|external links|outbound links|dofollow links)|links? (are|is) not "
                      r"(allowed|permitted|accepted)|we (do not|don'?t) (allow|accept|include|permit) (any )?links)\b", re.I)


def _int(s: str) -> int:
    return int(s.replace(",", ""))


def guideline_band(text: str) -> tuple[int, int, bool]:
    """(lowest, highest words, whether the guidelines named a length): "800 to 1,200 words", "between 1000 and 1500
    words", "at least 1,000 words", "no more than 1,200 words"; else the default band."""
    t = str(text or "")
    lo, hi = CONTRIBUTOR_WORDS
    m = re.search(r"(?:between\s+)?" + _N + _TO + _N + r"\s*words", t, re.I)
    if m:
        a, b = sorted((_int(m.group(1)), _int(m.group(2))))
        if 200 <= a <= b <= 5000:
            return a, b, True
    m = re.search(r"(?:at least|minimum(?: of)?|no (?:fewer|less) than|min\.?)\s*" + _N + r"\s*words", t, re.I)
    if m:
        a = _int(m.group(1))
        return a, max(a + 400, hi if hi > a else a + 600), True
    m = re.search(r"(?:at most|maximum(?: of)?|no more than|up to|under|max\.?)\s*" + _N + r"\s*words", t, re.I)
    if m:
        b = _int(m.group(1))
        return min(lo, max(300, b - 400)), b, True
    m = re.search(_N + r"\+?\s*words", t, re.I)
    if m:
        a = _int(m.group(1))
        if 200 <= a <= 5000:
            return a, a + 400, True
    return lo, hi, False


def bio_rule(guidelines: str) -> str:
    """none (the guidelines allow no author line), name (no links: the name alone) or name_site (the default)."""
    t = str(guidelines or "")
    if NO_BIO.search(t):
        return "none"
    if NO_LINKS.search(t):
        return "name"
    return "name_site"


def bio_line(profile: dict, guidelines: str = "") -> str:
    """The author line: the business's name and site and nothing else, as plain text (the host links it or not)."""
    b = (profile or {}).get("business") or {}
    name = _norm(b.get("name"))
    rule = bio_rule(guidelines)
    if rule == "none" or not name:
        return ""
    site = _host(b.get("site") or "")
    return name if rule == "name" or not site else "%s (%s)" % (name, site)


def _sender(profile: dict) -> tuple[str, str]:
    p = profile or {}
    voice = p.get("voice") or {}
    lk = p.get("links") or {}
    b = p.get("business") or {}
    return (_norm(lk.get("sender_name") or voice.get("sender_first_name") or b.get("owner_first_name")),
            _norm(b.get("name")))


def cover_note(profile: dict, host: str, title: str, words: int, bio: str, editor: str = "") -> str:
    who, biz = _sender(profile)
    hi = "Hi %s," % editor.split()[0] if _norm(editor) else "Hi,"
    bio_s = ("If you print an author line, here is ours: %s." % bio) if bio else \
        "Your guidelines ask for no author line, so there is none."
    lines = [hi, "", "Thank you for saying yes. Here is the article for %s: \"%s\", about %s words." % (
        host, title, "{:,}".format(int(words))),
        "It is written for your readers, with no links in it and nothing about our company in the text. %s" % bio_s,
        "If anything should change to fit your style, tell me and I will fix it.", "", who or "", biz or ""]
    return textrules.strip_dashes("\n".join(lines).rstrip() + "\n")


def reply_draft(profile: dict, host: str, title: str, editor: str = "") -> str:
    """The reply for the link thread (Instantly's Unibox), for a person to send: never sent from here."""
    who, _biz = _sender(profile)
    hi = "Thanks, %s." % editor.split()[0] if _norm(editor) else "Thank you."
    text = ("%s The article is ready: \"%s\". I can paste it into a reply or send it as a document, whichever is "
            "easier for you. Is there anything you need from me first?\n\n%s\n" % (hi, title, who or ""))
    return textrules.strip_dashes(text)


# ---------------------------------------------------------------------- the files
def _yq(s) -> str:
    return json.dumps(str(s), ensure_ascii=False)


def tags_for(topic: dict, profile: dict) -> list[str]:
    aid = topic.get("avatar") or avatars.GENERAL
    out: list[str] = []
    cluster = videoblog.NEUTRAL.get(aid, videoblog.NEUTRAL["general"])
    for t in (cluster, " ".join(w for w in WORD.findall((topic.get("keyword") or "").lower())
                                if w not in GENERIC and w not in _place_words(profile))[:40].strip(),
              (topic.get("place") or "").lower()):
        t = _norm(t)
        if t and t not in out:
            out.append(t)
    pl = content.places_of(profile or {})
    if pl["counties"] and len(pl["counties"]) == 1 and pl["counties"][0].lower() not in out:
        out.append(pl["counties"][0].lower())
    return out[:5]


def hero_path(profile: dict, slug: str) -> str:
    d = str(((profile or {}).get("blog") or {}).get("image_dir") or IMAGE_DIR)
    if not d.endswith("/"):
        d += "/"
    return "%s%s.webp" % (d, slug)


def astro_text(art: dict, profile: dict, day: date, tags=(), *, author: str = "", hero: str = "") -> str:
    """The post with exactly the Astro blog collection's frontmatter (title, description, pubDate, heroImage, tags,
    author; updatedDate left out on a new post) and the article, its Sources section kept."""
    b = (profile or {}).get("business") or {}
    author = _norm(author or ((profile or {}).get("blog") or {}).get("author") or b.get("name") or "")
    fm = ["---", "title: %s" % _yq(art["title"]), "description: %s" % _yq(art.get("meta") or ""),
          "pubDate: %s" % day.isoformat()]
    if hero:
        fm.append("heroImage: %s" % _yq(hero))
    fm.append("tags: [%s]" % ", ".join(_yq(t) for t in tags or []))
    if author:
        fm.append("author: %s" % _yq(author))
    fm.append("---")
    src = _sources_section(art)
    return "\n".join(fm) + "\n\n" + art["body"].strip() + "\n" + (("\n" + src + "\n") if src else "")


def parse_frontmatter(text: str) -> dict:
    """The frontmatter of a post written by astro_text, read back (a small YAML reader for its own lines)."""
    m = re.match(r"^---\n(.*?)\n---\n", str(text or ""), re.S)
    if not m:
        return {}
    out: dict = {}
    for ln in m.group(1).split("\n"):
        k, _, v = ln.partition(":")
        k, v = k.strip(), v.strip()
        if not k:
            continue
        try:
            out[k] = json.loads(v)
        except ValueError:
            out[k] = v
    return out


def video_first(profile: dict) -> bool:
    """The business's blog posts come from its own videos (profile blog.posts_from: "video"): the article writer then
    writes contributor articles only, and video_blog makes every blog post from a finished video."""
    return str(((profile or {}).get("blog") or {}).get("posts_from") or "").strip().lower() == "video"


VIDEO_FIRST_NOTE = ("this business's blog posts come from its videos (blog.posts_from is video): film the topic, then "
                    "ask Remy for video_blog with the captions; a contributor article for a site that said yes still "
                    "works")


def collection_keys(repo_path) -> tuple[str, ...] | None:
    """The blog collection's own frontmatter keys, read from <repo>/src/content/config.ts: the first-level keys of
    the object inside the first z.object({ ... }). None when the file is missing or no object is found, so the
    caller falls back to ASTRO_KEYS. A key the site does not know is dropped by Astro without a word, which is how
    a `draft: true` would go live and a `video` block would vanish; this is what catches it."""
    try:
        text = (Path(str(repo_path)) / "src" / "content" / "config.ts").read_text(encoding="utf-8")
    except OSError:
        return None
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"(?<![:\"'])//[^\n]*", " ", text)
    text = re.sub(r"\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`", '""', text)
    start = re.search(r"\bblog\s*=\s*defineCollection\s*\(", text)
    m = re.compile(r"z\s*\.\s*object\s*\(\s*\{").search(text, start.end() if start else 0)
    if not m:
        return None
    keys: list[str] = []
    depth, i, n, want_key = 1, m.end(), len(text), True
    while i < n and depth > 0:
        c = text[i]
        if c in "{([":
            depth, want_key = depth + 1, False
        elif c in "})]":
            depth -= 1
        elif c == "," and depth == 1:
            want_key = True
        elif depth == 1 and want_key and not c.isspace():
            want_key = False
            km = re.match(r"([A-Za-z_$][\w$]*)\s*\??\s*:", text[i:i + 120])
            if km:
                keys.append(km.group(1))
                i += km.end()
                continue
        i += 1
    return tuple(dict.fromkeys(keys)) or None


VIDEO_KEYS = ("youtubeId", "uploadDate", "duration", "title", "description", "thumbnail", "chapters")


def video_problems(v) -> list[str]:
    """What keeps a post's `video` block from the site's video contract (the site repo's docs/VIDEO-POSTS.md)."""
    if not isinstance(v, dict):
        return ["video is not a block of fields"]
    out = ["the video block carries %r, which the site does not know" % k for k in v if k not in VIDEO_KEYS]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", str(v.get("youtubeId") or "")):
        out.append("the video's youtubeId is not an 11-character YouTube id")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v.get("uploadDate") or "")[:10]):
        out.append("the video has no upload date (YYYY-MM-DD)")
    if not re.fullmatch(r"PT(?=\d)(?:\d+H)?(?:\d+M)?(?:\d+S)?", str(v.get("duration") or "")):
        out.append("the video has no length in the PT8M30S form: take it from YouTube Studio (duration)")
    chs = v.get("chapters")
    if chs is not None:
        if not (isinstance(chs, list) and chs and all(
                isinstance(c, dict) and isinstance(c.get("start"), int) and str(c.get("label") or "").strip()
                for c in chs)):
            out.append("the video's chapters are not a list of a start (whole seconds) and a label")
        else:
            starts = [c["start"] for c in chs]
            if starts[0] != 0 or any(b <= a for a, b in zip(starts, starts[1:])):
                out.append("the video's chapters must start at 0:00 and run in order")
    return out


def astro_problems(text: str, known=None) -> list[str]:
    """What keeps a post file from the Astro blog collection's schema (src/content/config.ts). known is the
    collection's own keys (collection_keys) when the site repo can be read; else ASTRO_KEYS."""
    fm = parse_frontmatter(text)
    out = []
    if not fm:
        return ["the file has no frontmatter"]
    keys = tuple(known) if known else ASTRO_KEYS
    for k in fm:
        if k not in keys:
            out.append("the frontmatter carries %r, which the blog collection does not know" % k)
    if "video" in fm and "video" in keys:
        out += video_problems(fm["video"])
    if "draft" in fm and not isinstance(fm["draft"], bool):
        out.append("draft is not true or false")
    if "metaTitle" in fm and not isinstance(fm["metaTitle"], str):
        out.append("metaTitle is not text")
    for k in ASTRO_REQUIRED:
        if not fm.get(k):
            out.append("the frontmatter has no %s" % k)
    for k in ("title", "description", "heroImage", "author"):
        if k in fm and not isinstance(fm[k], str):
            out.append("%s is not text" % k)
    if "tags" in fm and not (isinstance(fm["tags"], list) and all(isinstance(t, str) for t in fm["tags"])):
        out.append("tags is not a list of text")
    if fm.get("pubDate") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(fm["pubDate"])):
        out.append("pubDate is not a date (YYYY-MM-DD)")
    return out


def _sources_section(art: dict) -> str:
    srcs = art.get("sources") or []
    if not srcs:
        return ""
    return "## Sources\n\n" + "\n".join("- [%s](%s)" % (s.get("title") or s["url"], s["url"]) for s in srcs)


def markdown_text(art: dict, *, with_sources: bool = True) -> str:
    src = _sources_section(art) if with_sources else ""
    return "# %s\n\n%s\n%s" % (art["title"], art["body"].strip(), ("\n" + src + "\n") if src else "")


def _inline(s: str) -> str:
    out, last = [], 0
    for m in LINK_MD.finditer(s):
        out.append(_html.escape(s[last:m.start()], quote=False))
        out.append('<a href="%s">%s</a>' % (_html.escape(m.group(2), quote=True), _html.escape(m.group(1), quote=False)))
        last = m.end()
    out.append(_html.escape(s[last:], quote=False))
    t = "".join(out)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", t)
    return t


def md_to_html(md: str) -> str:
    out: list[str] = []
    bl = blocks(md)
    i = 0
    while i < len(bl):
        b = bl[i]
        if b["type"] in ("h1", "h2", "h3", "h4", "h5", "h6"):
            out.append("<%s>%s</%s>" % (b["type"], _inline(b["text"]), b["type"]))
        elif b["type"] == "p":
            out.append("<p>%s</p>" % _inline(b["text"]))
        elif b["type"] == "li":
            tag = "ol" if b.get("ordered") else "ul"
            items = []
            while i < len(bl) and bl[i]["type"] == "li" and bool(bl[i].get("ordered")) == (tag == "ol"):
                items.append("<li>%s</li>" % _inline(bl[i]["text"]))
                i += 1
            out.append("<%s>\n%s\n</%s>" % (tag, "\n".join(items), tag))
            continue
        elif b["type"] == "table":
            rows = b["rows"]
            head = "".join("<th>%s</th>" % _inline(c) for c in rows[0])
            body = "\n".join("<tr>%s</tr>" % "".join("<td>%s</td>" % _inline(c) for c in r) for r in rows[1:])
            out.append("<table>\n<thead><tr>%s</tr></thead>\n<tbody>\n%s\n</tbody>\n</table>" % (head, body))
        else:
            out.append("<p>%s</p>" % _html.escape(visible(b["text"]), quote=False))
        i += 1
    return "\n".join(out)


def html_text(art: dict) -> str:
    src = _sources_section(art)
    return "<h1>%s</h1>\n%s\n%s" % (_html.escape(art["title"], quote=False), md_to_html(art["body"]),
                                    md_to_html(src) if src else "")


def image_brief(art: dict, topic: dict, hero: str) -> str:
    place = topic.get("place") or "the area"
    return ("Hero image: %s, 1200 x 630, WebP. It shows an ordinary house exterior or a street of houses in %s, in "
            "daylight; no people's faces, no text, no logos, no house number. Alt text: %s." % (
                hero, place, _clip(art.get("title") or "", 100)))


# ---------------------------------------------------------------------- the release: one post into a local Astro repo
def release_astro(file, repo_path: str, slug: str, sha256: str = "") -> dict:
    """Copies one staged post into <repo_path>/src/content/blog/<slug>.md: never over an existing file, never outside
    that folder, never git (a person reads it, commits and pushes). {"ok", "path" or "why"}."""
    if not str(repo_path or "").strip():
        return {"ok": False, "why": "blog.repo_path is not set, so the file is the deliverable"}
    repo = Path(str(repo_path)).expanduser()
    if not repo.is_dir():
        return {"ok": False, "why": "blog.repo_path (%s) is not a folder on this machine" % repo}
    content_dir = repo / "src" / "content"
    if not content_dir.is_dir():
        return {"ok": False, "why": "%s has no src/content folder, so it is not an Astro site" % repo}
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", str(slug or "")) or len(slug) > 80:
        return {"ok": False, "why": "the slug '%s' is not plain words joined by hyphens" % slug}
    src = Path(str(file))
    if not src.is_file():
        return {"ok": False, "why": "the staged file is gone (%s)" % src.name}
    if sha256 and file_sha(src) != sha256:
        return {"ok": False, "why": "the post changed after it was staged; ask Remy to stage it again"}
    text = src.read_text(encoding="utf-8")
    known = collection_keys(repo)
    bad = astro_problems(text, known)
    if bad:
        if "video" in parse_frontmatter(text) and "video" not in (known or ASTRO_KEYS):
            return {"ok": False, "why": "the site's blog collection has no video block yet, so the post's video would "
                                        "be dropped: merge the video blog layout (docs/VIDEO-POSTS.md) first"}
        return {"ok": False, "why": "the post's frontmatter does not fit the blog collection: %s" % "; ".join(bad[:3])}
    blog = content_dir / "blog"
    dest = blog / ("%s.md" % slug)
    try:
        if dest.resolve().parent != blog.resolve():
            return {"ok": False, "why": "the post's place falls outside src/content/blog"}
    except OSError:
        return {"ok": False, "why": "the post's place could not be read"}
    if dest.exists():
        return {"ok": False, "why": "%s is already in the site, so nothing was overwritten" % dest.name}
    blog.mkdir(exist_ok=True)
    with open(dest, "xb") as f:
        f.write(text.encode("utf-8"))
    return {"ok": True, "path": str(dest)}
