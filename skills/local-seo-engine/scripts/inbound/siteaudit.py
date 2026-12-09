"""Crawl a small business website and check what local search cares about, page by page and site wide.

Portable: standard library plus requests, no SiftStack imports (the community skills carry this file).

It reads robots.txt and obeys it, stays on the site's own host, stops at max_pages, and waits between
requests. Per page: status and redirects, title, meta description, one H1, canonical, noindex, word
count, images without alt text, JSON-LD (via schema_ld), click-to-call links and the phone printed on
the page against the business's own, a lead form and whether consent language sits near it, viewport.
Site wide: robots.txt, sitemap.xml, HTTPS, duplicate titles and descriptions, broken internal links,
and the doorway check on pages that look like location pages (via pagecheck).

Each page also carries what the page tune-up (onpage.py) and the link graph (linkgraph.py) read, added
2026-12-07 without renaming or removing any earlier key: the H2 and H3 headings, the body paragraphs (text
in <p> and list items outside the menu, header, footer and sidebar, at most 60, each cut at 600
characters) with the links each holds, the table count, the links to the same host ("internal": href,
text, chrome when it sits in the menu, header, footer or sidebar, and template, which crawl() sets on a
link 80% or more of the crawled pages carry), the body copy and its word count, the phones printed, the
structured data's phones, rating markup and FAQ questions the page does not show, and an X-Robots-Tag
header. fetch_page() reads one page the crawl's way (robots.txt first).
"""
from __future__ import annotations

import re
import time
import urllib.robotparser
from collections import Counter, deque
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlparse, urlunparse

import requests

from . import nap, pagecheck, schema_ld

UA = "SiftStackSiteAudit/1.0 (+local SEO audit)"
SKIP_EXT = re.compile(r"\.(jpg|jpeg|png|gif|webp|svg|pdf|zip|mp4|mov|mp3|css|js|ico|xml|txt)(\?|$)", re.I)
CONSENT = re.compile(r"\b(consent|agree to receive|tcpa|by (submitting|clicking)|message and data rates|"
                     r"automated|opt[- ]out|reply stop)\b", re.I)

# What the richer page reads (2026-12-07). The menu, the footer and a sidebar are the site's chrome: links
# and words there are the same on every page, so they are kept apart from the page's own copy. A <header>
# counts as chrome only outside <main> and <article> (inside them it is the article's own heading block).
CHROME_TAGS = ("nav", "footer", "aside")
MAIN_TAGS = ("main", "article")
HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
# A <p> cannot hold any of these: one opening ends the paragraph in progress, as a browser reads it.
P_CLOSERS = {"address", "article", "aside", "blockquote", "div", "dl", "fieldset", "figure", "footer", "form",
             "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "main", "nav", "ol", "pre", "section", "table", "ul"}
MAX_PARAGRAPHS = 60          # COMMON_R4 contract 5: at most 60 paragraphs a page
PARAGRAPH_CHARS = 600        # COMMON_R4 contract 5: each cut at 600 characters
PARAGRAPH_MIN_WORDS = 3      # a button label or a lone link is not a paragraph
MAX_HEADINGS = 40
HEADING_CHARS = 200
MAX_LINKS = 300
BODY_CHARS = 15000           # the body copy kept per page for the copy checks; the word count is never cut
TEMPLATE_SHARE = 0.8         # COMMON_R4 contract 5: a link 80% or more of the crawled pages carry is the menu or footer
TEMPLATE_MIN_PAGES = 3       # with fewer pages every link would look like the menu
TRACKING = re.compile(r"^(utm_[a-z_]+|gclid|gbraid|wbraid|fbclid|msclkid|mc_cid|mc_eid|_ga|_gl)$", re.I)


def normalize_url(href: str, base: str = "") -> str:
    """An address the way the crawl compares them: absolute, no fragment, no tracking parameters, the scheme
    and host in lower case. '' for anything that is not an http(s) page address."""
    raw = (href or "").strip()
    if not raw:
        return ""
    try:
        u = urldefrag(urljoin(base, raw) if base else raw)[0]
        pu = urlparse(u)
    except ValueError:          # an address Python cannot read ("http://[a placeholder]/") is no page address
        return ""
    if pu.scheme.lower() not in ("http", "https") or not pu.netloc:
        return ""
    q = "&".join(x for x in pu.query.split("&") if x and not TRACKING.match(x.split("=", 1)[0]))
    return urlunparse((pu.scheme.lower(), pu.netloc.lower(), pu.path or "/", "", q, ""))


def url_key(url: str, base: str = "") -> str:
    """One key per page for comparing addresses: the host without www, the path in lower case without its
    trailing slash or index file, the query without tracking parameters; http and https are the same page. A
    path with no host (and no base) keys as the bare path."""
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        if base:
            raw = urljoin(base, raw)
        if "://" not in raw and not raw.startswith("/"):
            raw = "https://" + raw
        pu = urlparse(urldefrag(raw)[0])
    except ValueError:
        return ""
    host = pu.netloc.lower().removeprefix("www.")
    path = re.sub(r"/index\.(html?|php|aspx?)$", "/", (pu.path or "/").lower())
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    q = "&".join(sorted(x for x in pu.query.split("&") if x and not TRACKING.match(x.split("=", 1)[0])))
    return host + path + ("?" + q if q else "")


def _host(url: str) -> str:
    return urlparse(url or "").netloc.lower().removeprefix("www.")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _cut(text: str, n: int) -> str:
    """text cut to n characters at a word boundary."""
    if len(text) <= n:
        return text
    cut = text[:n]
    return cut[:cut.rfind(" ")].rstrip() if " " in cut else cut


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.meta: dict[str, str] = {}
        self.links: list[str] = []
        self.tel: list[str] = []
        self.h1: list[str] = []
        self.h2: list[str] = []
        self.imgs_no_alt = 0
        self.imgs = 0
        self.canonical = ""
        self.lang = ""
        self.forms = 0
        self.text_parts: list[str] = []
        self._stack: list[str] = []
        self._skip = 0
        # The richer page (2026-12-07): tracked apart from the fields above, which keep their old meaning.
        self.title_tag = ""
        self.title_count = 0
        self.headings: list[tuple[int, str, bool]] = []      # (level, text, sits in the chrome)
        self.paragraphs: list[str] = []
        self.paragraph_links: list[list[str]] = []
        self.tables = 0
        self.anchors: list[dict] = []
        self.mailto = 0
        self.body_parts: list[str] = []
        self.body_len = 0
        self.body_words = 0
        self._chrome = {t: 0 for t in CHROME_TAGS}
        self._headers: list[bool] = []
        self._main = 0
        self._svg = 0
        self._in_title = False
        self._head = False
        self._hcap: list | None = None
        self._block: dict | None = None
        self._anchor: dict | None = None

    # ---- the richer page's tracking
    def _in_chrome(self) -> bool:
        return any(self._chrome.values()) or any(self._headers)

    def _end_heading(self) -> None:
        level, parts, chrome = self._hcap
        self._hcap = None
        text = _cut(_clean(" ".join(parts)), HEADING_CHARS)
        if text and len(self.headings) < MAX_HEADINGS * 3:
            self.headings.append((level, text, chrome))

    def _end_anchor(self) -> None:
        a = self._anchor
        self._anchor = None
        if len(self.anchors) < MAX_LINKS * 2:
            self.anchors.append({"href": a["href"], "text": _cut(_clean(" ".join(a["parts"])), 120), "chrome": a["chrome"]})

    def _flush_block(self) -> None:
        b = self._block
        self._block = None
        text = _clean(" ".join(b["parts"]))
        if len(text.split()) >= PARAGRAPH_MIN_WORDS and len(self.paragraphs) < MAX_PARAGRAPHS:
            self.paragraphs.append(_cut(text, PARAGRAPH_CHARS))
            self.paragraph_links.append(list(b["links"]))

    def _track_start(self, tag: str, a: dict) -> None:
        if self._skip:
            return
        if tag == "svg":
            self._svg += 1
        if tag == "head":
            self._head = True
        elif tag == "body":
            self._head = False
        if tag == "title" and not self._svg:
            self.title_count += 1
            self._in_title = True
        if tag in MAIN_TAGS:
            self._main += 1
        if tag in CHROME_TAGS:
            self._chrome[tag] += 1
        elif tag == "header":
            self._headers.append(self._main == 0)
        if tag in P_CLOSERS and self._block is not None and self._block["tag"] == "p":
            self._flush_block()
        if tag in ("p", "li"):
            if self._block is not None:
                self._flush_block()
            if not self._in_chrome():
                self._block = {"tag": tag, "parts": [], "links": []}
        if tag in HEADINGS:
            if self._hcap is not None:
                self._end_heading()
            self._hcap = [int(tag[1]), [], self._in_chrome()]
        if tag == "table" and not self._in_chrome():
            self.tables += 1
        if tag == "a":
            if self._anchor is not None:
                self._end_anchor()
            href = (a.get("href") or "").strip()
            low = href.lower()
            if low.startswith("mailto:"):
                self.mailto += 1
            elif href and not low.startswith(("tel:", "javascript:", "#", "data:", "sms:")):
                self._anchor = {"href": href, "parts": [], "chrome": self._in_chrome()}
                if self._block is not None:
                    self._block["links"].append(href)
        if tag == "img" and self._anchor is not None and a.get("alt", "").strip():
            self._anchor["parts"].append(a["alt"].strip())

    def _track_end(self, tag: str) -> None:
        if self._skip:
            return
        if tag == "svg" and self._svg:
            self._svg -= 1
        if tag == "title":
            self._in_title = False
        if tag == "head":
            self._head = False
        if tag in HEADINGS and self._hcap is not None and self._hcap[0] == int(tag[1]):
            self._end_heading()
        if tag == "a" and self._anchor is not None:
            self._end_anchor()
        if self._block is not None:
            bt = self._block["tag"]
            if (tag == bt or (bt == "p" and tag in ("div", "section", "article", "main", "td", "body", "blockquote"))
                    or (bt == "li" and tag in ("ul", "ol", "body"))):
                self._flush_block()
        if tag in CHROME_TAGS and self._chrome[tag]:
            self._chrome[tag] -= 1
        elif tag == "header" and self._headers:
            self._headers.pop()
        if tag in MAIN_TAGS and self._main:
            self._main -= 1

    def _track_data(self, data: str) -> None:
        if self._in_title:
            self.title_tag += data
            return
        s = data.strip()
        if not s:
            return
        if self._hcap is not None:
            self._hcap[1].append(s)
        if self._anchor is not None:
            self._anchor["parts"].append(s)
        if self._block is not None:
            self._block["parts"].append(s)
        if not self._head and not self._in_chrome():
            self.body_words += len(s.split())
            if self.body_len < BODY_CHARS:
                self.body_parts.append(s)
                self.body_len += len(s) + 1

    def _finish(self) -> None:
        """Close whatever a broken or cut-off page left open."""
        if self._anchor is not None:
            self._end_anchor()
        if self._hcap is not None:
            self._end_heading()
        if self._block is not None:
            self._flush_block()

    def heading_texts(self, level: int, chrome: bool = False) -> list[str]:
        """The level's heading text, the chrome's own headings left out unless chrome is True."""
        return [t for lv, t, ch in self.headings if lv == level and (chrome or not ch)][:MAX_HEADINGS]

    @property
    def body_text(self) -> str:
        return _cut(_clean(" ".join(self.body_parts)), BODY_CHARS)

    # ---- the parser's own handlers
    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        self._track_start(tag, a)
        self._stack.append(tag)
        if tag in ("script", "style", "noscript", "template"):
            self._skip += 1
        if tag == "html":
            self.lang = a.get("lang", "")
        elif tag == "meta":
            name = (a.get("name") or a.get("property") or "").lower()
            if name:
                self.meta[name] = a.get("content", "")
        elif tag == "link" and "canonical" in a.get("rel", "").lower():
            self.canonical = a.get("href", "")
        elif tag == "a" and a.get("href"):
            href = a["href"].strip()
            if href.lower().startswith("tel:"):
                self.tel.append(href[4:])
            else:
                self.links.append(href)
        elif tag == "img":
            self.imgs += 1
            if not a.get("alt", "").strip():
                self.imgs_no_alt += 1
        elif tag == "form":
            self.forms += 1

    def handle_endtag(self, tag):
        self._track_end(tag)
        if tag in ("script", "style", "noscript", "template") and self._skip:
            self._skip -= 1
        if self._stack and self._stack[-1] == tag:
            self._stack.pop()

    def handle_data(self, data):
        if self._skip:
            return
        self._track_data(data)
        cur = self._stack[-1] if self._stack else ""
        if cur == "title":
            self.title += data
        elif cur == "h1":
            self.h1.append(data.strip())
        elif cur == "h2":
            self.h2.append(data.strip())
        if data.strip():
            self.text_parts.append(data.strip())

    @property
    def text(self) -> str:
        return re.sub(r"\s+", " ", " ".join(self.text_parts)).strip()


def parse(html: str) -> _Page:
    p = _Page()
    try:
        p.feed(html or "")
    except Exception:  # noqa: BLE001  (a broken page still yields what was read)
        pass
    try:
        p._finish()
    except Exception:  # noqa: BLE001
        pass
    p.h1 = [h for h in p.h1 if h]
    return p


def _internal(anchors: list[dict], url: str) -> list[dict]:
    """The page's links to its own host, one per page linked: {href, text, template, chrome}. A page linked
    from both the menu and the copy counts as linked from the copy (chrome False)."""
    out: dict[str, dict] = {}
    host = _host(url)
    for a in anchors:
        u = normalize_url(a.get("href") or "", url)
        if not u or _host(u) != host:
            continue
        k = url_key(u)
        cur = out.get(k)
        if cur is None:
            if len(out) < MAX_LINKS:
                out[k] = {"href": u, "text": a.get("text") or "", "template": False, "chrome": bool(a.get("chrome"))}
        elif cur["chrome"] and not a.get("chrome"):
            cur["chrome"] = False
            cur["text"] = a.get("text") or cur["text"]
        elif not cur["text"] and a.get("text"):
            cur["text"] = a["text"]
    return list(out.values())


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (text or "").lower())).strip()


def _strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", " ", str(text or ""))


def _compact(node: dict) -> dict:
    """The parts of a JSON-LD node schema_ld.check reads, small enough to keep with every crawled page."""
    out: dict = {}
    t = node.get("@type")
    if isinstance(t, list):
        out["@type"] = [str(x) for x in t if x][:6]
    elif t:
        out["@type"] = str(t)
    for k in ("name", "telephone", "url", "logo", "image"):
        v = node.get(k)
        if isinstance(v, str) and v:
            out[k] = v[:200]
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = str(v)
    if node.get("aggregateRating"):
        out["aggregateRating"] = True
    addr = node.get("address")
    if isinstance(addr, dict) and addr.get("streetAddress"):
        out["address"] = {"streetAddress": str(addr["streetAddress"])[:120]}
    return out


def _schema_facts(nodes: list[dict], visible: str) -> dict:
    """What the page's structured data claims, set beside what the page shows: every telephone in it, whether
    any rating or review markup sits anywhere in it, and the FAQ questions whose question or answer the page
    does not show (Google's rule: FAQ markup only for text on the page)."""
    phones: set[str] = set()
    rating = [False]

    def walk(v, depth=0):
        if depth > 12:
            return
        if isinstance(v, dict):
            t = v.get("@type")
            if any(str(x) in ("Review", "AggregateRating") for x in (t if isinstance(t, list) else [t]) if x):
                rating[0] = True
            for k, x in v.items():
                if k in ("aggregateRating", "review", "reviews") and x:
                    rating[0] = True
                if k == "telephone" and isinstance(x, (str, int)) and not isinstance(x, bool):
                    d = nap.phone_digits(str(x))
                    if d:
                        phones.add(d)
                walk(x, depth + 1)
        elif isinstance(v, list):
            for x in v:
                walk(x, depth + 1)

    for n in nodes:
        walk(n)
    seen = _plain(visible)
    hidden: list[str] = []
    for n in nodes:
        if "FAQPage" not in schema_ld.types_of([n]):
            continue
        ents = n.get("mainEntity")
        for q in (ents if isinstance(ents, list) else [ents]):
            if not isinstance(q, dict):
                continue
            name = _clean(_strip_tags(q.get("name") or ""))
            ans = q.get("acceptedAnswer")
            ans = ans[0] if isinstance(ans, list) and ans else ans
            atext = _clean(_strip_tags((ans or {}).get("text") if isinstance(ans, dict) else ""))
            first = " ".join(_plain(atext).split()[:12])
            if name and (_plain(name) not in seen or (first and first not in seen)):
                hidden.append(name[:160])
    return {"schema_phones": sorted(phones), "schema_rating": rating[0], "faq_hidden": hidden[:10],
            "jsonld": [_compact(n) for n in nodes][:20]}


def check_page(url: str, status: int, html: str, profile: dict | None = None, *, headers=None) -> dict:
    """Everything wrong with one page, as plain sentences, plus the facts the site checks need. headers, when
    given (the crawl passes the response's), adds the X-Robots-Tag header."""
    p = parse(html)
    b = (profile or {}).get("business") or {}
    issues: list[str] = []
    title = re.sub(r"\s+", " ", p.title).strip()
    desc = p.meta.get("description", "").strip()
    if status >= 400:
        issues.append("answers HTTP %s" % status)
    if not title:
        issues.append("no title")
    elif len(title) > 65:
        issues.append("title is %d characters (Google shows about 60)" % len(title))
    elif len(title) < 20:
        issues.append("title is only %d characters" % len(title))
    if not desc:
        issues.append("no meta description")
    elif len(desc) > 160:
        issues.append("meta description is %d characters (about 155 show)" % len(desc))
    if len(p.h1) == 0:
        issues.append("no H1")
    elif len(p.h1) > 1:
        issues.append("%d H1 headings" % len(p.h1))
    robots = p.meta.get("robots", "").lower()
    if "noindex" in robots:
        issues.append("marked noindex")
    if "viewport" not in p.meta:
        issues.append("no mobile viewport tag")
    if p.imgs_no_alt:
        issues.append("%d of %d images have no alt text" % (p.imgs_no_alt, p.imgs))
    words = len(p.text.split())
    nodes, ld_errors = schema_ld.extract(html)
    issues.extend(ld_errors)
    phones_on_page = {nap.phone_digits(x) for x in re.findall(r"\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}", p.text)}
    phones_on_page |= {nap.phone_digits(t) for t in p.tel}
    phones_on_page.discard("")
    ours = nap.phone_digits(b.get("phone", ""))
    if ours and phones_on_page and ours not in phones_on_page:
        issues.append("the page prints a phone that is not the business phone")
    if ours and not p.tel:
        issues.append("no click-to-call link")
    tracking = sorted(phones_on_page - {ours}) if ours else []
    if p.forms and not CONSENT.search(p.text):
        issues.append("a lead form with no consent language near it (TCPA)")
    out = {"url": url, "status": status, "title": title, "description": desc, "h1": p.h1[:3], "words": words,
           "canonical": p.canonical, "noindex": "noindex" in robots, "forms": p.forms, "tel_links": len(p.tel),
           "other_phones": len(tracking), "schema_types": schema_ld.types_of(nodes), "issues": issues,
           "links": p.links, "text": p.text}
    # The richer page (COMMON_R4 contract 5 and the page tune-up's inputs), added beside the keys above.
    xr = ""
    for k, v in dict(headers or {}).items():
        if str(k).lower() == "x-robots-tag":
            xr = str(v or "")
    host = _host(url)
    plinks = []
    for links in p.paragraph_links:
        keep = []
        for h in links:
            u = normalize_url(h, url)
            if u and _host(u) == host and u not in keep:
                keep.append(u)
        plinks.append(keep)
    out.update({
        "title_tag": _clean(p.title_tag), "title_count": p.title_count,
        "h1_all": [t for lv, t, _ch in p.headings if lv == 1][:MAX_HEADINGS],
        "h2": p.heading_texts(2), "h3": p.heading_texts(3),
        "paragraphs": list(p.paragraphs), "paragraph_links": plinks, "tables": p.tables,
        "internal": _internal(p.anchors, url), "body_words": p.body_words, "body_text": p.body_text,
        "phones": sorted(phones_on_page), "images": p.imgs, "images_no_alt": p.imgs_no_alt, "mailto": p.mailto,
        "schema_errors": list(ld_errors), "x_robots": xr, "noindex_header": "noindex" in xr.lower(),
    })
    out.update(_schema_facts(nodes, p.text))
    return out


def fetch_page(url: str, *, session=None, profile: dict | None = None, timeout: float = 20.0) -> dict:
    """One page read the way the crawl reads one: robots.txt asked first, our user agent, the same checks.
    The page keeps its full text ("text") and links ("links"). A page robots.txt keeps us out of comes back as
    {"url", "status": 0, "blocked": True, "issues": [...]}; an unreachable one with status 0 and the reason."""
    http = session or requests.Session()
    try:
        http.headers.update({"User-Agent": UA})
    except Exception:  # noqa: BLE001  (a stand-in session without headers)
        pass
    u = urlparse(url if "://" in (url or "") else "https://" + (url or ""))
    full = urlunparse((u.scheme or "https", u.netloc, u.path or "/", "", u.query, ""))
    robots = urllib.robotparser.RobotFileParser()
    try:
        r = http.get("%s://%s/robots.txt" % (u.scheme or "https", u.netloc), timeout=timeout)
        if r.status_code == 200 and "html" not in r.headers.get("content-type", ""):
            robots.parse(r.text.splitlines())
        else:
            robots.parse([])
    except Exception:  # noqa: BLE001  (no robots.txt to read is no rule against us)
        robots.parse([])
    if not robots.can_fetch(UA, full):
        return {"url": full, "status": 0, "blocked": True, "issues": ["robots.txt asks crawlers not to read this page"]}
    try:
        r = http.get(full, timeout=timeout, allow_redirects=True)
    except Exception as exc:  # noqa: BLE001  (one page that does not answer is said, not raised)
        return {"url": full, "status": 0, "issues": ["unreachable: %s" % str(exc)[:80]]}
    final = getattr(r, "url", "") or full
    if "html" not in (r.headers.get("content-type", "") or ""):
        return {"url": final, "status": r.status_code, "issues": ["not an HTML page"]}
    res = check_page(final, r.status_code, r.text, profile, headers=r.headers)
    if getattr(r, "history", None):
        res["redirected_from"] = full
    return res


def mark_templates(pages: list[dict]) -> set:
    """Set template on every link that 80% or more of the crawled pages carry (the menu, the footer, a
    site-wide button). Returns those pages' keys. Needs TEMPLATE_MIN_PAGES pages that answered.

    A link in the menu or footer (chrome) is template when 80% of the pages link to that page at all. A link in
    a page's own copy is template only when 80% of the pages link to that page from their copy too (a menu the
    theme did not put in a <nav>, or a button every page repeats), so one sentence that links to a page the menu
    also carries still counts as a link from the copy."""
    live = [p for p in pages if isinstance(p.get("internal"), list) and 0 < int(p.get("status") or 0) < 400]
    if len(live) < TEMPLATE_MIN_PAGES:
        return set()
    seen: Counter = Counter()
    in_copy: Counter = Counter()
    for p in live:
        keys = {}
        for ln in p["internal"]:
            k = url_key(ln.get("href") or "")
            if k:
                keys[k] = keys.get(k, False) or not ln.get("chrome")
        for k, copy_link in keys.items():
            seen[k] += 1
            if copy_link:
                in_copy[k] += 1
    line = TEMPLATE_SHARE * len(live)
    tmpl = {k for k, n in seen.items() if n >= line}
    for p in live:
        for ln in p["internal"]:
            k = url_key(ln.get("href") or "")
            ln["template"] = (k in tmpl) if ln.get("chrome") else (in_copy[k] >= line)
    return tmpl


SITEMAP_PATHS = ("/sitemap.xml", "/sitemap_index.xml", "/sitemap-index.xml", "/wp-sitemap.xml")
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")


def sitemap_pages(http, base: str, robots_text: str = "", *, timeout: float = 20.0,
                  max_children: int = 5) -> tuple[list[str], str]:
    """(the page addresses a sitemap lists, the sitemap that listed them). The Sitemap lines in robots.txt are
    read first (Google reads them too), then the usual names. A sitemap index is followed into at most
    max_children of its sitemaps, so its child sitemaps are never mistaken for pages. ([], '') when none answers.
    Live 2026-12-08: a site whose sitemap is /sitemap-index.xml, named in robots.txt, was reported as having none."""
    cands = [u.strip() for u in re.findall(r"(?im)^\s*sitemap:\s*(\S+)", robots_text or "")]
    cands += [base.rstrip("/") + p for p in SITEMAP_PATHS]
    for u in dict.fromkeys(cands):
        try:
            r = http.get(u, timeout=timeout)
        except requests.RequestException:
            continue
        if r.status_code != 200:
            continue
        text = r.text or ""
        locs = _LOC.findall(text)
        if "<sitemapindex" in text.lower():
            pages: list[str] = []
            for child in locs[:max_children]:
                try:
                    c = http.get(child, timeout=timeout)
                except requests.RequestException:
                    continue
                if c.status_code == 200:
                    pages += _LOC.findall(c.text or "")
            locs = pages
        if locs:
            return locs, u
    return [], ""


def crawl(start: str, *, max_pages: int = 60, delay_s: float = 0.6, timeout: float = 20.0,
          session: requests.Session | None = None, profile: dict | None = None) -> dict:
    """Crawl from start on its own host and check every page. Returns the per-page results and the
    site-wide findings. Never leaves the host; obeys robots.txt for our user agent."""
    http = session or requests.Session()
    http.headers.update({"User-Agent": UA})
    root = urlparse(start if "://" in start else "https://" + start)
    base = "%s://%s" % (root.scheme, root.netloc)
    host = root.netloc.lower().removeprefix("www.")
    robots = urllib.robotparser.RobotFileParser()
    site: dict = {"start": base, "robots_txt": False, "sitemap": 0, "sitemap_url": "", "https": root.scheme == "https",
                  "issues": []}
    robots_text = ""
    try:
        r = http.get(base + "/robots.txt", timeout=timeout)
        if r.status_code == 200 and "html" not in r.headers.get("content-type", ""):
            site["robots_txt"] = True
            robots_text = r.text
            robots.parse(r.text.splitlines())
            if re.search(r"(?im)^\s*disallow:\s*/\s*$", r.text) and re.search(r"(?im)^\s*user-agent:\s*\*", r.text):
                site["issues"].append("robots.txt blocks the whole site for every crawler")
        else:
            robots.parse([])
    except requests.RequestException:
        robots.parse([])
    sitemap_urls, site["sitemap_url"] = sitemap_pages(http, base, robots_text, timeout=timeout)
    site["sitemap"] = len(sitemap_urls)
    site["sitemap_urls"] = sitemap_urls[:500]
    if not site["sitemap"]:
        site["issues"].append("no sitemap found (robots.txt names none, and none of %s answers with pages)"
                              % ", ".join(SITEMAP_PATHS))
    if not site["robots_txt"]:
        site["issues"].append("no robots.txt")
    seen: set[str] = set()
    queue = deque([base + "/"] + [u for u in sitemap_urls if urlparse(u).netloc.lower().removeprefix("www.") == host])
    pages: list[dict] = []
    broken: list[tuple[str, int]] = []
    # One fetch per page: "/x" and "/x/", www and the bare host, http and https are one page (live 2026-12-08: the
    # sitemap's and the links' spellings of each address were both fetched, 53 results for 35 pages, and every
    # page's own title read as used twice). A page a redirect already reached is not kept again.
    crawled: set[str] = set()
    while queue and len(pages) < max_pages:
        url = urldefrag(queue.popleft())[0]
        if url_key(url) in seen or SKIP_EXT.search(url):
            continue
        seen.add(url_key(url))
        if not robots.can_fetch(UA, url):
            continue
        try:
            r = http.get(url, timeout=timeout, allow_redirects=True)
        except requests.RequestException as exc:
            broken.append((url, 0))
            pages.append({"url": url, "status": 0, "issues": ["unreachable: %s" % str(exc)[:80]], "links": [], "text": ""})
            continue
        if r.status_code >= 400:
            broken.append((url, r.status_code))
        ctype = r.headers.get("content-type", "")
        if "html" not in ctype:
            continue
        if url_key(r.url) in crawled:
            continue
        crawled.add(url_key(r.url))
        seen.add(url_key(r.url))
        res = check_page(r.url, r.status_code, r.text, profile, headers=r.headers)
        if r.history:
            res["redirected_from"] = url
        pages.append(res)
        for href in res["links"]:
            try:
                nxt = urldefrag(urljoin(r.url, href))[0]
                pu = urlparse(nxt)
            except ValueError:  # a link the page wrote that no browser could follow
                continue
            if pu.scheme in ("http", "https") and pu.netloc.lower().removeprefix("www.") == host \
                    and url_key(nxt) not in seen:
                queue.append(nxt)
        time.sleep(delay_s)
    mark_templates(pages)
    titles = Counter(p.get("title") for p in pages if p.get("title"))
    descs = Counter(p.get("description") for p in pages if p.get("description"))
    dup_titles = [t for t, n in titles.items() if n > 1]
    dup_descs = [d for d, n in descs.items() if n > 1]
    if dup_titles:
        site["issues"].append("%d titles are used on more than one page" % len(dup_titles))
    if dup_descs:
        site["issues"].append("%d meta descriptions are used on more than one page" % len(dup_descs))
    if broken:
        site["issues"].append("%d pages answer an error or are unreachable" % len(broken))
    if not any(p.get("schema_types") for p in pages):
        site["issues"].append("no page carries structured data")
    area = (profile or {}).get("service_area") or {}
    places = list(area.get("cities") or []) + list(area.get("counties") or []) + list(area.get("neighborhoods") or [])
    loc_pages = {p["url"]: p.get("text", "") for p in pages
                 if places and any(re.search(r"\b%s\b" % re.escape(x.lower()), p["url"].lower().replace("-", " "))
                                   for x in places)}
    doorway = pagecheck.review(loc_pages, places) if len(loc_pages) >= 2 else None
    if doorway and doorway["verdict"] != "clean":
        site["issues"].append("location pages: %s" % doorway["verdict"])
    for p in pages:
        p.pop("links", None)
        p.pop("text", None)
    return {"site": site, "pages": pages, "broken": broken, "duplicate_titles": dup_titles,
            "duplicate_descriptions": dup_descs, "doorway": doorway, "crawled": len(pages)}


def summary(audit: dict, top: int = 8) -> list[str]:
    """The audit in plain lines, most important first."""
    lines = list(audit["site"]["issues"])
    counts = Counter(i for p in audit["pages"] for i in p.get("issues", []) if not i.startswith("title is"))
    for issue, n in counts.most_common(top):
        lines.append("%s (%d page%s)" % (issue, n, "" if n == 1 else "s"))
    return lines
