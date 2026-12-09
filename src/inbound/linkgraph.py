"""The site's internal links: who links to whom from their own copy, the pages nobody links to, and the links
worth adding, each with the real sentence and an anchor copied word for word from it (Scout, round 4, 2026-12-07).

Portable: standard library plus onpage and siteaudit. Nothing here reads the network or edits a page: a person
places every link.

The input is siteaudit.crawl(...)["pages"]. A link counts when it sits in a page's own copy: not the menu, header,
footer or sidebar ("chrome"), and not a link 80% or more of the pages carry ("template", which the crawl marks).

    graph(pages)                links in and out per page, the orphans, the pages over 15 links in or 8 out
    orphans(pages)              the pages no other page links to from its copy (the home page aside)
    suggest_links_to(url, ...)  COMMON_R4 contract 4: up to max_links {source, anchor, sentence, score}
    plan(pages, keyword_map)    suggestions for every money page and orphan, money pages first, allocated with
                                the caps below

The score needs no model and no embeddings: the share of the target's title, H1 and main keyword words the source
paragraph also says, plus ORPHAN_BONUS when nothing links to the target yet, plus MONEY_BONUS for a seller lead
page and a paragraph about selling, less PROMO_PENALTY for a promotional anchor. Each further link to the same
target is worth DECAY of the one before, and allocation is greedy on that decayed value (a candidate whose value
fell is queued again at its true value), with at most MAX_PER_PAGE new links on one page, MAX_PER_TARGET to one
page, one link per pair of pages and new links at least SPACING paragraphs apart.
"""
from __future__ import annotations

import heapq
import re
from collections import Counter, defaultdict

from . import onpage
from .siteaudit import url_key

ORPHAN_BONUS = 1.2       # TASK_I round 4 (the link research's orphan weight): a page nobody links to gains most
MONEY_BONUS = 0.5        # TASK_I round 4: a seller lead page, from a paragraph about selling
PROMO_PENALTY = 0.6      # TASK_I round 4: "best", "#1", "cheap" in the anchor reads as a sales pitch
DECAY = 0.75             # TASK_I round 4: each further link to the same target is worth 0.75 of the last
MAX_PER_PAGE = 3         # TASK_I round 4: at most 3 new links on one page
MAX_PER_TARGET = 8       # TASK_I round 4: at most 8 new links to one page
SPACING = 2              # the link research: at least 2 paragraphs between two new links on one page
PARA_MIN_WORDS = 15      # a caption or a button label is not where a reader follows a link (the research used
#                          paragraphs of 120 characters or more)
ANCHOR_MIN, ANCHOR_MAX = 2, 6      # COMMON_R4 contract 4: anchors are 2 to 6 words, copied exactly
ANCHOR_SKIP_WORDS = 4    # the link research: never inside the paragraph's first 4 words
MIN_SCORE = 0.1          # a suggestion worth less than this is not worth a person's time
MAX_PHRASES = 4
WEAK_OPENERS = frozenset("a an the this that these those our your my their his her its we you they i it here more "
                         "click read learn see check visit go use".split())
BOILER = re.compile(r"\b(cookie|cookies|newsletter|subscribe|all rights reserved|privacy policy|terms of service)\b", re.I)
SELLING = re.compile(r"\b(sell|selling|sold|offer|offers|cash|closing|close on|buy your|buyer|buyers)\b", re.I)
# The words an anchor may leave out of its phrase: every short word but "as" and "is". "Sell your house as is" says
# "sell house as is" and plain "sell your house" does not (live 2026-12-08: the close form treats short words as
# optional, so the as-is page's phrase would have taken every "sell your house" on the site); "buy houses in
# Maryville" still says "We Buy Houses in Maryville". "How much work" against How It Works is on_topic's to refuse.
LINK_FILLER = frozenset(onpage.STOP) - {"as", "is"}
# A phrase is worth searching for in body copy when it carries a word that tells the page apart from every other
# page of a home buying site.
COMMON = frozenset("sell selling sold house houses home homes property properties cash fast quick quickly buy buyer "
                   "buyers we us offer company".split())
# A phrase right after a negation is a figure of speech, not a reference to the page (live 2026-12-08: "That's not how
# it works." in a myths post was offered as a link to How It Works). The tokenizer splits "isn't" into "isn" and "t".
NEGATION = frozenset({"not", "no", "never", "nor", "cannot"})
NEGATED = frozenset({"isn", "aren", "wasn", "weren", "don", "doesn", "didn", "won", "can", "couldn", "shouldn",
                     "wouldn", "hasn", "haven", "hadn", "ain"})
# A listing page (a blog's front page, a category, tag, author or paged archive) is a feed of other pages' cards: its
# words are those pages' summaries, never copy anyone edits there.
LIST_PATH = re.compile(r"^/(blog|news|articles?|posts?|guides?|resources?|learn|insights|library)/?$|"
                       r"/(category|categories|tag|tags|author|page)/", re.I)
SUMMARY_MIN_WORDS = 8


# ---------------------------------------------------------------------- the graph
def _live(pages) -> list[dict]:
    return [p for p in pages or [] if isinstance(p, dict) and p.get("url") and 0 < int(p.get("status") or 0) < 400]


def graph(pages: list[dict]) -> dict:
    """{"measured", "pages": {key: {"url", "in": [keys], "out": [keys], "links_in", "links_out"}}, "orphans",
    "over_in", "over_out"}. measured is False when no page carries its links (an older crawl): then nothing here
    may be read as zero."""
    live = _live(pages)
    measured = any(isinstance(p.get("internal"), list) for p in live)
    alias: dict[str, str] = {}
    nodes: dict[str, dict] = {}
    for p in live:
        k = url_key(p["url"])
        nodes.setdefault(k, {"url": p["url"], "in": set(), "out": set()})
        if p.get("redirected_from"):
            alias[url_key(p["redirected_from"])] = k
    for p in live:
        k = url_key(p["url"])
        for ln in onpage.contextual_links(p):
            t = url_key(ln.get("href") or "")
            t = alias.get(t, t)
            if not t or t == k:
                continue
            nodes[k]["out"].add(t)
            if t in nodes:
                nodes[t]["in"].add(k)
    out = {k: {"url": n["url"], "in": sorted(n["in"]), "out": sorted(n["out"]), "links_in": len(n["in"]),
               "links_out": len(n["out"])} for k, n in nodes.items()}
    orphan = []
    if measured:
        for p in live:
            k = url_key(p["url"])
            if k not in out or out[k]["links_in"] or onpage.path_of(p["url"]).rstrip("/") == "":
                continue
            if p.get("noindex") or p.get("noindex_header"):
                continue
            canon = str(p.get("canonical") or "")
            if canon and url_key(canon, base=p["url"]) != k:
                continue
            if onpage.page_type(p, None) not in onpage.RANKING_TYPES:
                continue      # the about, contact and legal pages live in the menu by design
            if p["url"] not in orphan:
                orphan.append(p["url"])
    return {"measured": measured, "pages": out, "orphans": orphan,
            "over_in": [n["url"] for n in out.values() if n["links_in"] > onpage.OVER_IN],
            "over_out": [n["url"] for n in out.values() if n["links_out"] > onpage.OVER_OUT]}


def orphans(pages: list[dict]) -> list[str]:
    """The pages meant to rank that no other crawled page links to from its copy: a menu or footer link alone does
    not count. The home page, a noindex page, a page whose canonical names another, and the about, contact and
    legal pages (which live in the menu by design) are never orphans. [] when the crawl did not record links
    (graph()["measured"] says which)."""
    return graph(pages)["orphans"]


# ---------------------------------------------------------------------- anchors
def _sig(text: str) -> set[str]:
    return {s for s, _a, _b in onpage.tokens(text) if s not in onpage.STOP and len(s) > 1}


def _essential(phrase: str) -> set[str]:
    """The phrase's words an anchor must keep (stems), filler words and a trailing state aside."""
    words = [w.lower() for w in onpage.WORD.findall(phrase or "")]
    if len(words) > 1 and words[-1] in onpage.STATES:
        words = words[:-1]
    return {onpage.stem(w) for w in words if w not in LINK_FILLER}


def find_anchor(paragraph: str, phrases: list[str]) -> tuple[str, int]:
    """(anchor, its offset in the paragraph): the first phrase the paragraph says in close form, keeping every word
    of the phrase but filler, as the exact words of the paragraph, 2 to 6 words, not starting with a weak word and
    not inside the first 4 words. A one-word match takes the next (or the previous) real word with it. ('', -1)
    when no phrase fits."""
    toks = onpage.tokens(paragraph)
    words = [paragraph[a:b].lower() for _s, a, b in toks]
    for ph in phrases:
        parts = onpage._parts(ph)
        if not parts:
            continue
        need = _essential(ph)
        for i in range(len(toks)):
            m = onpage._match_at(toks, i, parts, 1)
            if not m:
                continue
            a, b = m
            if not need <= {toks[k][0] for k in range(a, b + 1)}:
                continue
            if b - a + 1 == 1:
                if b + 1 < len(toks) and words[b + 1] not in onpage.STOP:
                    b += 1
                elif a - 1 >= 0 and words[a - 1] not in onpage.STOP and words[a - 1] not in WEAK_OPENERS:
                    a -= 1
            while a < b and words[a] in WEAK_OPENERS:
                a += 1
            n = b - a + 1
            if not ANCHOR_MIN <= n <= ANCHOR_MAX or a < ANCHOR_SKIP_WORDS or words[a] in WEAK_OPENERS:
                continue
            if _negated(words, a):
                continue
            start, end = toks[a][1], toks[b][2]
            return paragraph[start:end], start
    return "", -1


def _negated(words: list[str], a: int) -> bool:
    if a >= 1 and words[a - 1] in NEGATION:
        return True
    return a >= 2 and words[a - 1] == "t" and words[a - 2] in NEGATED


def _flat(text) -> str:
    return " ".join(onpage.WORD.findall(str(text or "").lower()))


def _summaries(pages) -> list[str]:
    """Every crawled page's meta description, as words. A paragraph that repeats one is that page's summary shown as
    its lead or on its card, filled in from the description by the site's template (live 2026-12-08: a post's
    description, on the post as its lead and on the blog's front page as its card, was offered twice as a place for
    a link)."""
    return [f for f in (_flat(p.get("description")) for p in _live(pages)) if len(f.split()) >= SUMMARY_MIN_WORDS]


def _is_summary(paragraph: str, summaries: list[str]) -> bool:
    f = _flat(paragraph)
    if len(f.split()) < SUMMARY_MIN_WORDS:
        return False
    return any(f.startswith(s) or s.startswith(f) for s in summaries)


def sentence_of(paragraph: str, offset: int) -> str:
    """The sentence of the paragraph that holds the character at offset, as written."""
    for m in re.finditer(r"[^.!?]+(?:[.!?]+|$)", paragraph):
        if m.start() <= offset < m.end():
            return m.group(0).strip()
    return paragraph.strip()


def promotional(anchor: str) -> bool:
    return bool(onpage.PROMO.search(anchor or ""))


TOPIC_STOP = {"how", "what", "why", "when", "where", "who", "which", "much", "many", "it", "its", "our", "your",
              "you", "we", "us", "my", "can", "do", "does", "get", "here", "there"}


def _root(word: str) -> str:
    """A light stem for comparing topics: selling and sell, inherited and inherit, houses and house, taxes and tax."""
    w = word.lower()
    for suf in ("ing", "ed"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[:-len(suf)]
    if re.search(r"(sses|xes|ches|shes)$", w):
        return w[:-2]
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    return w


def topic_words(text: str) -> set[str]:
    """The words that say what a page is about: real words, less question and filler words, each stemmed so
    "selling" and "sell" are one word."""
    return {_root(w) for w in _sig(text) if w not in TOPIC_STOP}


def page_topic(page: dict, phrases: list[str]) -> set[str]:
    """A target page's topic words: its title's lead (the brand after a separator left out), its H1s, its phrases."""
    title = onpage.title_of(page)
    lead = ([s for s in onpage.SEP_RX.split(title) if s.strip()] or [""])[0]
    return topic_words(" ".join([lead] + onpage.h1s_of(page) + list(phrases)))


def on_topic(anchor: str, topic: set[str], names=()) -> bool:
    """An anchor fits the target page when it says one of the page's own names or phrases and nothing else ("how it
    works" for How It Works), or when at least two of its topic words are the page's and at most one is not
    ("selling an inherited property" fits a page on inherited houses; "how foreclosure works" and "how much work"
    do not fit How It Works, whose one topic word is too thin to place a link on)."""
    sig = _sig(anchor)
    if sig and any(sig == _sig(n) for n in names or ()):
        return True
    words = topic_words(anchor)
    return len(words & topic) >= 2 and len(words - topic) <= 1


# ---------------------------------------------------------------------- candidates and the allocation
def _target_info(target_url: str, pages: list[dict]) -> dict:
    key = url_key(target_url)
    page = next((p for p in _live(pages) if url_key(p["url"]) == key), None) or {"url": target_url}
    return {"key": key, "url": page.get("url") or target_url, "page": page}


def _candidates(target: dict, phrases: list[str], pages: list[dict], g: dict, *, money: bool) -> list[dict]:
    key = target["key"]
    page = target["page"]
    want = _sig(" ".join([onpage.title_of(page)] + onpage.h1s_of(page)[:1] + list(phrases[:1])))
    # The target's topic words: an anchor must carry at least two of them and at most one word outside them.
    # Live 2026-12-08: close-form matching linked "how foreclosure works" and "how much work" (about repairs) to a
    # page titled How It Works; a one-word topic is too thin to place a link on by itself.
    topic = page_topic(page, phrases)
    title = onpage.title_of(page)
    names = [s for s in onpage.SEP_RX.split(title) if s.strip()][:1] + onpage.h1s_of(page) + list(phrases)
    orphan = g["measured"] and key in g["pages"] and not g["pages"][key]["links_in"] \
        and onpage.path_of(target["url"]).rstrip("/") != ""
    summaries = _summaries(pages)
    # The room left under the caps: a target already linked from more than OVER_IN pages' copy needs no more, and a
    # source already linking out to OVER_OUT pages takes none (live 2026-12-08: the home page, linked from more than
    # 15 pages, was still offered a new link while the same report listed it as over the cap).
    room_in = onpage.OVER_IN - int(((g["pages"].get(key) or {}).get("links_in")) or 0) if g["measured"] else onpage.OVER_IN
    if room_in <= 0:
        return []
    out = []
    for p in _live(pages):
        sk = url_key(p["url"])
        if sk == key or p.get("noindex") or p.get("noindex_header"):
            continue
        if LIST_PATH.search(onpage.path_of(p["url"]) or ""):
            continue          # a listing page's words are other pages' cards
        room_out = onpage.OVER_OUT - int(((g["pages"].get(sk) or {}).get("links_out")) or 0) if g["measured"] \
            else onpage.OVER_OUT
        if room_out <= 0:
            continue
        if key in (g["pages"].get(sk) or {}).get("out", []):
            continue          # it already links to the target from its copy: one link per pair of pages
        paras = p.get("paragraphs") or []
        plinks = p.get("paragraph_links") or []
        for i, para in enumerate(paras):
            para = str(para or "")
            if len(para.split()) < PARA_MIN_WORDS or BOILER.search(para) or _is_summary(para, summaries):
                continue
            here = {url_key(h) for h in (plinks[i] if i < len(plinks) else [])}
            if key in here:
                continue
            anchor, off = find_anchor(para, phrases)
            if not anchor or not on_topic(anchor, topic, names):
                continue
            overlap = (len(_sig(para) & want) / float(len(want))) if want else 0.0
            raw = overlap + (ORPHAN_BONUS if orphan else 0.0) + (MONEY_BONUS if money and SELLING.search(para) else 0.0) \
                - (PROMO_PENALTY if promotional(anchor) else 0.0)
            out.append({"source": p["url"], "target": target["url"], "anchor": anchor,
                        "sentence": sentence_of(para, off), "raw": round(raw, 4), "paragraph": i, "orphan": bool(orphan),
                        "room_out": room_out, "room_in": room_in})
    return out


def _allocate(cands: list[dict], *, max_per_page: int, max_per_target: int, decay: float = DECAY) -> list[dict]:
    """Greedy on each candidate's decayed value: the best remaining candidate always wins, a candidate whose value
    fell since it was queued is queued again at its true value, and the caps hold."""
    heap = [(-c["raw"], c["source"], c["target"], c["paragraph"], i) for i, c in enumerate(cands)]
    heapq.heapify(heap)
    per_page: Counter = Counter()
    per_target: Counter = Counter()
    pairs: set = set()
    used: dict[str, list[int]] = defaultdict(list)
    chosen = []
    while heap:
        neg, src, tgt, par, i = heapq.heappop(heap)
        c = cands[i]
        val = c["raw"] * (decay ** per_target[tgt])
        if val < -neg - 1e-9:
            heapq.heappush(heap, (-val, src, tgt, par, i))
            continue
        if val < MIN_SCORE or per_page[src] >= min(max_per_page, c.get("room_out", max_per_page)) or \
                per_target[tgt] >= min(max_per_target, c.get("room_in", max_per_target)) or (src, tgt) in pairs:
            continue
        if any(abs(par - j) <= SPACING for j in used[src]):
            continue
        chosen.append(dict(c, score=round(val, 3)))
        per_page[src] += 1
        per_target[tgt] += 1
        pairs.add((src, tgt))
        used[src].append(par)
    return chosen


def _public(c: dict) -> dict:
    return {"source": c["source"], "anchor": c["anchor"], "sentence": c["sentence"], "score": c["score"],
            "target": c["target"]}


def suggest_links_to(target_url: str, phrases: list[str], pages: list[dict], *, max_links: int = 5) -> list[dict]:
    """COMMON_R4 contract 4: up to max_links (never more than MAX_PER_TARGET) links to add to target_url, best
    first, each {"source", "anchor", "sentence", "score"} (and "target"). One link per source page; a source page
    that already links to the target from its copy, or a paragraph that does, is passed over."""
    phrases = [str(x).strip() for x in phrases or [] if str(x or "").strip()]
    if not phrases:
        return []
    target = _target_info(target_url, pages)
    g = graph(pages)
    money = onpage.page_type(target["page"], {}) in onpage.MONEY_TYPES
    cands = _candidates(target, phrases, pages, g, money=money)
    picked = _allocate(cands, max_per_page=1, max_per_target=max(1, min(int(max_links), MAX_PER_TARGET)))
    return [_public(c) for c in sorted(picked, key=lambda c: (-c["score"], c["source"]))]


def placeless(text: str, profile: dict | None = None) -> str:
    """The phrase as body copy says it: the service area's place names and a trailing state taken out ("sell house as
    is knoxville tn" is "sell house as is"), a dangling "in" with them; the phrase itself when under 2 words would be
    left."""
    out = " %s " % re.sub(r"\s+", " ", str(text or "")).strip()
    for pl in sorted(onpage.places(profile), key=len, reverse=True):
        out = re.sub(r"(?i)(?<![A-Za-z0-9])(in\s+)?%s(?![A-Za-z0-9])" % re.escape(pl), " ", out)
    words = [w for w in re.sub(r"[,|]", " ", out).split()]
    while len(words) > 1 and words[-1].lower().strip(".") in onpage.STATES | {"in", "near", "of"}:
        words.pop()
    return " ".join(words) if len(words) >= 2 else str(text or "").strip()


def _slug_phrase(url: str) -> str:
    """The page's own address as words ("/sell-inherited-house/" says "sell inherited house"), when it is 2 to 6
    words long and carries a word that tells the page apart."""
    parts = [x for x in onpage.path_of(url).strip("/").split("/") if x]
    if not parts:
        return ""
    words = [w for w in re.split(r"[-_]+", parts[-1].lower()) if w and not w.isdigit()]
    if not ANCHOR_MIN <= len(words) <= ANCHOR_MAX:
        return ""
    telling = {onpage.stem(w) for w in words} - {onpage.stem(w) for w in COMMON} - onpage.STOP - LINK_FILLER
    return " ".join(words) if telling else ""


def phrases_for(page: dict, keyword_map=None, profile: dict | None = None) -> list[str]:
    """The words a link to this page may use, each as body copy says it (no place name): the keyword map's main
    keyword and its other searches for the page, else the page's main keyword (its H1), then a short H1, the title's
    lead and the page's address, up to MAX_PHRASES. Live 2026-12-08: a site whose headings are slogans ("You
    Inherited a House. Now What?") had nothing a paragraph would ever say, and 11 pages got no link at all."""
    url = page.get("url") or ""
    me = url_key(url)
    rows = keyword_map if keyword_map is not None else onpage.load_keyword_map()
    mine = [r for r in rows or [] if isinstance(r, dict) and r.get("keyword") and r.get("target_url")
            and url_key(str(r["target_url"]), base=url) == me and r.get("status") != "skip"]
    mine.sort(key=lambda r: (not r.get("main"), -float(r.get("priority") or 0)))
    out = [placeless(str(r["keyword"]), profile) for r in mine]
    if not out:
        kw, _src = onpage.main_keyword(page, [], None, profile=profile)
        if kw and len(kw.split()) <= 8:
            out.append(kw)
    for h in onpage.h1s_of(page)[:1]:
        if len(h.split()) <= ANCHOR_MAX:
            out.append(h)
    title = onpage.title_of(page)
    if title:
        lead = [s for s in onpage.SEP_RX.split(title) if s.strip()][0].strip()
        if lead.lower() != onpage.brand(profile).lower():
            short = lead if len(lead.split()) <= ANCHOR_MAX else placeless(lead, profile)
            if len(short.split()) <= ANCHOR_MAX:
                out.append(short)
    slug = _slug_phrase(url)
    if slug:
        out.append(slug)
    seen, keep = set(), []
    for x in out:
        k = " ".join(sorted(_sig(x)))
        if k and k not in seen and not onpage.NEAR_ME.search(x):
            seen.add(k)
            keep.append(x)
    return keep[:MAX_PHRASES]


def plan(pages: list[dict], keyword_map=None, *, max_per_page: int = MAX_PER_PAGE, max_per_target: int = MAX_PER_TARGET,
         profile: dict | None = None) -> dict:
    """The links worth adding across the site: suggestions for every money page (home, service, area, situation)
    and every orphan, money pages first, allocated together under the caps. {"measured", "pages", "targets":
    [{"url", "type", "phrases", "orphan", "links_in", "suggestions"}], "suggestions" (all, best first), "orphans",
    "over_in", "over_out"}."""
    live = _live(pages)
    g = graph(live)
    seen: set = set()
    targets = []
    for p in live:
        k = url_key(p["url"])
        if k in seen:
            continue
        seen.add(k)
        t = onpage.page_type(p, profile)
        is_orphan = p["url"] in g["orphans"]
        if t in onpage.MONEY_TYPES or is_orphan:
            targets.append({"url": p["url"], "type": t, "orphan": is_orphan,
                            "links_in": (g["pages"].get(k) or {}).get("links_in") if g["measured"] else None,
                            "phrases": phrases_for(p, keyword_map, profile), "page": p})
    order = {"service": 0, "situation": 1, "area": 2, "home": 3}
    targets.sort(key=lambda x: (x["type"] not in onpage.MONEY_TYPES, not x["orphan"], order.get(x["type"], 9), x["url"]))
    cands = []
    for t in targets:
        if t["phrases"]:
            cands += _candidates({"key": url_key(t["url"]), "url": t["url"], "page": t["page"]}, t["phrases"], live, g,
                                 money=t["type"] in onpage.MONEY_TYPES)
    picked = _allocate(cands, max_per_page=max(1, int(max_per_page)), max_per_target=max(1, int(max_per_target)))
    by_target: dict[str, list] = defaultdict(list)
    for c in picked:
        by_target[c["target"]].append(_public(c))
    out_targets = [{"url": t["url"], "type": t["type"], "phrases": t["phrases"], "orphan": t["orphan"],
                    "links_in": t["links_in"], "suggestions": sorted(by_target.get(t["url"], []), key=lambda c: -c["score"])}
                   for t in targets]
    return {"measured": g["measured"], "pages": len(live), "targets": out_targets,
            "suggestions": [_public(c) for c in sorted(picked, key=lambda c: (-c["score"], c["source"], c["target"]))],
            "orphans": list(g["orphans"]), "over_in": list(g["over_in"]), "over_out": list(g["over_out"])}


def lines(result: dict, top: int = 3) -> list[str]:
    """The plan in plain lines: the orphans, then the best links to add, with where and which words."""
    out = []
    if not result.get("measured"):
        return ["Internal links: no data (the crawl did not record each page's links; a fresh crawl does)."]
    orph = result.get("orphans") or []
    if orph:
        out.append("%d orphan page%s, which no other page links to from its copy: %s." % (
            len(orph), "" if len(orph) == 1 else "s", ", ".join(onpage.path_of(u) for u in orph[:6])
            + (" and %d more" % (len(orph) - 6) if len(orph) > 6 else "")))
    else:
        out.append("Every page has a link from another page's copy.")
    for s in (result.get("suggestions") or [])[:top]:
        out.append("On %s, link the words '%s' to %s (in: \"%s\")." % (
            onpage.path_of(s["source"]), s["anchor"], onpage.path_of(s["target"]), s["sentence"][:140]))
    return out


ROW_FIELDS = ["source", "anchor", "sentence", "target", "score"]
ORPHAN_FIELDS = ["url", "type", "link_from", "anchor", "sentence", "note"]
NO_FIT = ("no page on the site says words that fit it yet: add a sentence about it to a related page, or link it "
          "from the home page's copy")


def orphan_rows(result: dict) -> list[dict]:
    """One row an orphan of a plan(): the best page to link it from, the words and the sentence, or what to do
    when no page says words that fit it."""
    out = []
    for url in result.get("orphans") or []:
        t = next((x for x in result.get("targets") or [] if x.get("url") == url), None) or {}
        best = (t.get("suggestions") or [{}])[0]
        out.append({"url": url, "type": t.get("type", ""), "link_from": best.get("source", ""),
                    "anchor": best.get("anchor", ""), "sentence": best.get("sentence", ""),
                    "note": "" if best else NO_FIT})
    return out
