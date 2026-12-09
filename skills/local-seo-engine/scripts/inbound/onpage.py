"""The page tune-up: one page's type, its main keyword, and the checks for that type, each with the exact current
text, a suggested change and when it is done, in the order to fix them (Scout, round 4, 2026-12-07).

Portable: standard library plus nap, pagecheck, schema_ld and siteaudit. The seller avatars (their seed phrases) and
the keyword map (fanout) are read when the package carries them; without them the built-in situation words and the
page's own H1 stand in. Nothing here reads the network.

A page is the dict siteaudit.check_page, fetch_page or crawl makes. A post and a service page are not judged on the
same things, so the type comes first (classify, page_type) and the checks follow it:
  every page meant to rank   title, meta description, one H1 holding the main keyword, indexability, the structured
                             data says only what the page shows, the business phone, a way to reach the business,
                             image alt text, keyword stuffing
  posts                      question H2s, links out from the copy and links in, one table on a comparison topic,
                             the post word floor
  service, area, situation   local substance and the "another city" test (masked shingles against the sibling pages
                             and a rival's page), click to call, the money page word floor
A missing input is said in not_checked, never scored as a failure. A suggestion is a rewrite only where the change
is mechanical (a title cut to 60 characters with the keyword moved forward, a description sized to range from the
page's own sentences); anywhere else the finding says what to change and never invents copy.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from . import nap, pagecheck, schema_ld
from .siteaudit import url_key

# ---------------------------------------------------------------------- thresholds (each with its source)
TITLE_MAX = 60             # Google shows about 60 characters of a title (round 4 research: the page gate, 60 or fewer)
TITLE_HALF = 0.5           # the main keyword starts in the first half of the title (round 4 research: the page gate)
DESC_MIN, DESC_MAX = 70, 160   # the meta description range (round 4 research: the page gate, 70 to 160)
POST_LINKS_OUT_MIN = 2     # a post with fewer than 2 links out from its copy fails (round 4 research: the post checklist)
LINKS_IN_MIN = 1           # a page no other page links to from its copy fails, the home page aside (round 4: the link gate)
POST_QUESTION_SHARE = 0.5  # half or more of a post's H2s are seller questions (the answer capsule method; a closing H2
#                            such as "Next steps" may stay as it is)
LOCAL_FACTS_MIN = 5        # five or more local facts the sibling pages do not share (pagecheck.review's clean rule)
SIMILAR_MAX = pagecheck.DOORWAY   # 0.5: half the wording shared once places and numbers are masked reads the same
#                                   for a business in another city (pagecheck; TASK_I round 4)
DENSITY_MAX = 0.03         # the main keyword over 3% of the words reads as stuffing (TASK_I, round 4)
DENSITY_MIN_WORDS = 100    # under 100 words a keyword density means nothing
NEAR_ME_MAX = 1            # "near me" is a national total and never a page's target (COMMON_R4 rule 4): more than once
#                            on a page is written for a crawler, not a seller
THIN_WORDS = pagecheck.THIN_WORDS   # 300: a page under 300 words is thin (the local SEO playbook, via pagecheck)
POST_WORDS_MIN = 900       # the floor every post is written to (videoblog.WORDS_MIN, from the content playbook's 900
#                            to 2,200 words)
MONEY_WORDS_MIN = THIN_WORDS   # a money page's floor when no rival page is given to compare against
RIVAL_LEVEL = 0.95         # within 5% of the lowest rival is level, not a gap (COMMON_R4 rule 1)
OVER_IN, OVER_OUT = 15, 8  # more than 15 links in or 8 out from the copy reads as forced (round 4 research: link caps)

TYPES = ("home", "service", "area", "situation", "post", "about", "contact", "other")
MONEY_TYPES = ("home", "service", "area", "situation")      # the seller lead pages
RANKING_TYPES = MONEY_TYPES + ("post",)                      # the pages meant to rank
SEVERITY = ("fix first", "fix", "consider")
TYPE_WORDS = {"home": "home page", "service": "service page", "area": "area page", "situation": "situation page",
              "post": "post", "about": "about page", "contact": "contact page", "other": "page"}

WORD = re.compile(r"[A-Za-z0-9]+")
STOP = frozenset("a an and are as at be by do for from i if in is it its me my of on or our so that the this to us "
                 "was we with you your".split())
STATES = frozenset("al ak az ar ca co ct de fl ga hi id il in ia ks ky la me md ma mi mn ms mo mt ne nv nh nj nm ny nc "
                   "nd oh ok or pa ri sc sd tn tx ut vt va wa wv wi wy dc".split())
HOME_PATHS = {"/", "/index.html", "/index.htm", "/index.php", "/home"}
POST_PATH = re.compile(r"/(blog|news|articles?|posts?|guides?|resources?|learn|insights|library)/[^/]+")
DATE_PATH = re.compile(r"/(19|20)\d{2}/\d{1,2}/")
ABOUT_PATH = re.compile(r"^/(about|about-us|our-story|our-team|team|who-we-are|meet-the-team|our-company)(/|$)")
CONTACT_PATH = re.compile(r"^/(contact|contact-us|get-in-touch|reach-us|reach-out)(/|$)")
OTHER_PATH = re.compile(r"^/(faq|faqs|frequently-asked-questions|privacy|privacy-policy|terms|terms-of-service|"
                        r"terms-and-conditions|disclaimer|sitemap|cookie-policy|accessibility|careers|reviews|"
                        r"testimonials)(/|$)")
POST_SCHEMA = {"BlogPosting", "Article", "NewsArticle", "TechArticle", "Report"}
QUESTION_START = re.compile(r"^(how|what|why|when|where|who|which|can|should|do|does|did|is|are|will|would|could)\b")
# A headline is an article's question only when it starts with a question word as written (not "Can't") and either
# ends with "?" or reads like one ("How much", "How to", "What is"). Live 2026-12-08: "How It Works" and a seller
# page's "Can't Afford the Repairs? Don't Bother." were read as articles and left out of the money pages.
QUESTION_WORDS = frozenset("how what why when where who which can should do does did is are will would could".split())
QUESTION_SHAPE = frozenset("to do does did is are can should will would could much many long often soon fast i you we "
                           "my your a an the".split())
SERVICE_PHRASES = ("we buy houses", "we buy homes", "sell my house", "sell your house", "sell my home", "sell your home",
                   "sell a house", "sell house fast", "sell your property", "cash offer", "cash for houses",
                   "cash for homes", "cash home buyer", "cash house buyer", "home buyers", "house buyers",
                   "buy your house", "buy your home", "get an offer", "get a fair", "how it works", "our process",
                   "sell to us")
# Built-in situation words, for a package without the seller avatars; with them, their seed phrases are added.
SITUATION_TERMS = ("inherited", "inheritance", "probate", "executor", "foundation problem", "foundation issue",
                   "fire damage", "fire damaged", "water damage", "hoarder", "code violation", "fixer upper",
                   "needs repairs", "needing repairs", "major repairs", "rental property", "with tenants",
                   "tenant occupied", "landlord", "vacant", "abandoned", "relocating", "relocation", "downsize",
                   "downsizing", "divorce", "jointly owned", "co owned", "siblings", "foreclosure",
                   "behind on taxes", "behind on property taxes", "property taxes", "delinquent taxes", "tax sale",
                   "behind on payments", "back taxes", "tax lien", "before auction", "bankruptcy", "mold")
COMPARE_RX = re.compile(r"\b(vs|versus|compare|comparison|compared|options|pros and cons|which is better|"
                        r"difference between|or list|or sell|or rent|realtor or|agent or|cash offer or)\b")
NEAR_ME = re.compile(r"\bnear me\b", re.I)
PROMO = re.compile(r"(\bbest\b|#1|\bnumber one\b|\bcheap\b|\bcheapest\b|\btop rated\b|\bguaranteed?\b)", re.I)


def _sep_rx():
    # Title separators: a bar, a colon, or a spaced hyphen, en dash, em dash or middle dot. The dashes are built
    # from their code points so no dash character ever sits in this file.
    return re.compile(r"\s*\|\s*|:\s+|\s+(?:-|%s|%s|%s)\s+" % (chr(0x2013), chr(0x2014), chr(0x00b7)))


SEP_RX = _sep_rx()


# ---------------------------------------------------------------------- words and the close-form match
def _q(text) -> str:
    """Text as a finding quotes it: one line, its dashes made plain hyphens."""
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    return s.replace(chr(0x2013), "-").replace(chr(0x2014), "-")


def stem(word: str) -> str:
    """A plural folded to its singular, enough to call houses and house one word."""
    w = word.lower()
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("sses", "shes", "ches", "xes", "zes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def tokens(text: str) -> list[tuple[str, int, int]]:
    """(stem, start, end) for every word, the offsets into text itself."""
    return [(stem(m.group(0)), m.start(), m.end()) for m in WORD.finditer(text or "")]


def _parts(keyword: str) -> list[tuple[str, bool]]:
    """The keyword's words: (stem, optional). Short filler words and a trailing two-letter state are optional;
    a keyword made only of them keeps every word."""
    words = [m.group(0).lower() for m in WORD.finditer(keyword or "")]
    out = [(stem(w), w in STOP or (i == len(words) - 1 and len(words) > 1 and w in STATES)) for i, w in enumerate(words)]
    if out and all(o for _s, o in out):
        out = [(s, False) for s, _o in out]
    return out


def _match_at(toks, i: int, parts, max_gap: int):
    j, k, gaps, first, last = i, 0, 0, None, None
    while k < len(parts):
        s, opt = parts[k]
        if j < len(toks) and toks[j][0] == s:
            first = j if first is None else first
            last = j
            j, k = j + 1, k + 1
            continue
        if opt:
            k += 1
            continue
        if first is not None and gaps < max_gap and j < len(toks):
            gaps, j = gaps + 1, j + 1
            continue
        return None
    return (first, last) if first is not None else None


def find(text: str, keyword: str, max_gap: int = 3, toks=None):
    """The first place text holds keyword in its close form: its words in order, up to max_gap other words
    between them, plurals and singulars alike, filler words and a trailing state optional. (start, end) offsets
    into text, or None."""
    parts = _parts(keyword)
    if not parts:
        return None
    toks = tokens(text) if toks is None else toks
    for i in range(len(toks)):
        m = _match_at(toks, i, parts, max_gap)
        if m:
            return toks[m[0]][1], toks[m[1]][2]
    return None


def holds(text: str, keyword: str, max_gap: int = 3) -> bool:
    return bool(keyword) and find(text, keyword, max_gap) is not None


def count(text: str, keyword: str, max_gap: int = 1) -> int:
    """How many times text says keyword (close form, at most max_gap words inside), never overlapping."""
    parts = _parts(keyword)
    toks = tokens(text)
    n, i = 0, 0
    while parts and i < len(toks):
        m = _match_at(toks, i, parts, max_gap)
        if m:
            n += 1
            i = m[1] + 1
        else:
            i += 1
    return n


def _norm(text: str) -> str:
    return " ".join(m.group(0).lower() for m in WORD.finditer(text or ""))


def _has_term(norm_text: str, terms) -> str:
    for t in terms:
        if re.search(r"\b%s\b" % re.escape(t), norm_text):
            return t
    return ""


# ---------------------------------------------------------------------- the profile and the optional sources
def places(profile: dict | None) -> list[str]:
    """The service area's place names: cities, counties (bare and with County) and neighborhoods."""
    area = (profile or {}).get("service_area") or {}
    out: list[str] = []
    for c in area.get("counties") or []:
        c = str(c or "").strip()
        if c:
            out += [c, c if c.lower().endswith(" county") else "%s County" % c]
    out += [str(x).strip() for x in list(area.get("cities") or []) + list(area.get("neighborhoods") or []) if str(x).strip()]
    seen, keep = set(), []
    for x in out:
        if x.lower() not in seen:
            seen.add(x.lower())
            keep.append(x)
    return keep


def home_city(profile: dict | None) -> str:
    b = (profile or {}).get("business") or {}
    a = (profile or {}).get("service_area") or {}
    return str(((b.get("address") or {}).get("city")) or next(iter(a.get("cities") or []), "") or "").strip()


def brand(profile: dict | None) -> str:
    return str(((profile or {}).get("business") or {}).get("name") or "").strip()


def our_phone(profile: dict | None) -> str:
    return nap.phone_digits(str(((profile or {}).get("business") or {}).get("phone") or ""))


_SEEDS: list[str] | None = None


def situation_seeds() -> list[str]:
    """The seller avatars' Google seed phrases, when the package carries the avatars; [] when it does not."""
    global _SEEDS
    if _SEEDS is None:
        seeds: list[str] = []
        try:
            from . import avatars
            for aid in avatars.ORDER:
                g = (avatars.AVATARS.get(aid) or {}).get("google") or {}
                seeds += [str(x) for x in list(g.get("phrase") or []) + list(g.get("exact") or []) if str(x or "").strip()]
        except ImportError:
            seeds = []
        except Exception:  # noqa: BLE001  (an avatar table that does not read leaves the built-in words)
            seeds = []
        _SEEDS = seeds
    return _SEEDS


def load_keyword_map() -> list[dict]:
    """The keyword map's rows (builder H's fanout.load_map, COMMON_R4 contract 2), [] without it."""
    try:
        from . import fanout
    except ImportError:
        return []
    try:
        rows = fanout.load_map()
    except Exception:  # noqa: BLE001  (no map yet, or one that does not read: the page's own words stand in)
        return []
    return [r for r in rows or [] if isinstance(r, dict)]


# ---------------------------------------------------------------------- the page's own facts
def title_of(page: dict) -> str:
    return _q(page.get("title_tag") or page.get("title") or "")


def h1s_of(page: dict) -> list[str]:
    raw = page.get("h1_all") if isinstance(page.get("h1_all"), list) else page.get("h1")
    return [_q(h) for h in raw or [] if _q(h)]


def text_of(page: dict) -> str:
    """The page's own copy: its body (menu and footer left out), else its paragraphs, else all its text."""
    if page.get("body_text"):
        return str(page["body_text"])
    if page.get("paragraphs"):
        return " ".join(str(x) for x in page["paragraphs"])
    return str(page.get("text") or "")


def words_of(page: dict) -> int:
    if page.get("body_words") is not None:
        return int(page.get("body_words") or 0)
    if page.get("words") is not None:
        return int(page.get("words") or 0)
    return len(pagecheck.words(text_of(page)))


def path_of(url: str) -> str:
    return urlparse(url or "").path or "/"


def contextual_links(page: dict) -> list[dict]:
    """Links from the page's own copy to another page on the site: not the menu, header, footer or sidebar,
    not a link nearly every page carries, not the page itself."""
    me = url_key(page.get("url") or "")
    return [ln for ln in page.get("internal") or [] if not ln.get("template") and not ln.get("chrome")
            and url_key(ln.get("href") or "") not in ("", me)]


def links_in(page: dict, siblings) -> int | None:
    """How many other crawled pages link to this one from their copy; None when there is nothing to count from
    (no siblings, or an older crawl without links)."""
    sib = [s for s in siblings or [] if isinstance(s, dict)]
    if not any(isinstance(s.get("internal"), list) for s in sib):
        return None
    me = url_key(page.get("url") or "")
    alias = {url_key(page.get("redirected_from") or "")} - {""}
    n = 0
    for s in sib:
        sk = url_key(s.get("url") or "")
        if not sk or sk == me:
            continue
        if any(url_key(ln.get("href") or "") in ({me} | alias) for ln in contextual_links(s)):
            n += 1
    return n


# ---------------------------------------------------------------------- the type
def _strip_brand(text: str, name: str) -> str:
    if not name:
        return text
    return re.sub(re.escape(name), " ", text or "", flags=re.I)


def classify(page: dict, profile: dict | None = None) -> dict:
    """{"type", "confidence" (0 to 1), "evidence"}: what kind of page this is, read from its address, title, H1,
    headings and structured data, the service area's places and the seller avatars' seed phrases. Each type is
    tried in a fixed order and the first that fits wins, so the evidence names the one signal that decided it."""
    url = str(page.get("url") or "")
    path = path_of(url).lower()
    bare = path.rstrip("/") or "/"
    name = brand(profile)
    title = _strip_brand(title_of(page), name)
    h1 = _strip_brand(" ".join(h1s_of(page)[:1]), name)
    slug = " ".join(WORD.findall(path.lower()))
    n_title, n_h1 = _norm(title), _norm(h1)
    types = set(str(t) for t in page.get("schema_types") or [])
    jl = page.get("jsonld") or []
    for n in jl:
        t = n.get("@type")
        types.update(str(x) for x in (t if isinstance(t, list) else [t]) if x)

    def out(t, c, why):
        return {"type": t, "confidence": c, "evidence": why}

    if bare in HOME_PATHS or bare == "/":
        return out("home", 1.0, "the address is the site's home page")
    if types & POST_SCHEMA:
        return out("post", 0.95, "its structured data marks it %s" % sorted(types & POST_SCHEMA)[0])
    if POST_PATH.search(path) or DATE_PATH.search(path):
        return out("post", 0.9, "the address sits in the site's articles (%s)" % path)
    if ABOUT_PATH.search(path):
        return out("about", 0.95, "the address is %s" % path)
    if CONTACT_PATH.search(path):
        return out("contact", 0.95, "the address is %s" % path)
    if OTHER_PATH.search(path):
        return out("other", 0.9, "the address is %s (a page that does not sell or teach)" % path)
    if n_h1.startswith("about ") or n_h1 == "about" or n_title.startswith("about "):
        return out("about", 0.8, "its %s starts with About" % ("H1" if n_h1.startswith("about") else "title"))
    if n_h1.startswith("contact") or n_title.startswith("contact"):
        return out("contact", 0.8, "its %s starts with Contact" % ("H1" if n_h1.startswith("contact") else "title"))
    q_h1, q_title = asks(" ".join(h1s_of(page)[:1])), asks(title)
    if q_h1 or q_title:
        return out("post", 0.7, "its %s asks a question, the way an article does" % ("H1" if q_h1 else "title"))
    for where, text, conf in (("address", slug, 0.85), ("H1", n_h1, 0.8), ("title", n_title, 0.8)):
        if not text:
            continue
        seed = next((s for s in situation_seeds() if holds(text, s, max_gap=2)), "")
        term = seed or _has_term(text, SITUATION_TERMS)
        if term:
            return out("situation", conf, "its %s names a seller's situation ('%s')" % (where, term))
    plist = places(profile)
    city = home_city(profile).lower()
    service_any = _has_term(slug, SERVICE_PHRASES) or _has_term(n_h1, SERVICE_PHRASES) or _has_term(n_title, SERVICE_PHRASES)
    named = next((p for p in plist if re.search(r"\b%s\b" % re.escape(p.lower()), slug)), "")
    if named:
        if named.lower() == city and service_any:
            return out("service", 0.75, "its address names the home city and the service ('%s')" % service_any)
        return out("area", 0.85, "its address names a place it serves (%s)" % named)
    if "Service" in types:
        return out("service", 0.85, "its structured data marks it a Service")
    if service_any:
        where = "address" if _has_term(slug, SERVICE_PHRASES) else ("H1" if _has_term(n_h1, SERVICE_PHRASES) else "title")
        return out("service", 0.75, "its %s names the service ('%s')" % (where, service_any))
    named = next((p for p in plist if re.search(r"\b%s\b" % re.escape(p.lower()), n_h1 + " " + n_title)), "")
    if named and named.lower() != city:
        return out("area", 0.7, "its H1 or title names a place it serves (%s)" % named)
    return out("other", 0.3, "nothing on it says what kind of page it is")


def asks(text: str) -> bool:
    """The headline asks the question an article answers: a question word as written first, then a "?" at its end or a
    question's second word ("How much is my house worth", "What is probate?"; never "How It Works" or "Can't Afford
    the Repairs? Don't Bother.")."""
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    words = raw.split(" ")
    if not raw or words[0].lower().strip("\"'(") not in QUESTION_WORDS:
        return False
    second = words[1].lower().strip(",.?!:;\"'()") if len(words) > 1 else ""
    return raw.endswith("?") or second in QUESTION_SHAPE


def page_type(page: dict, profile: dict | None = None) -> str:
    """home, service, area, situation, post, about, contact or other."""
    return classify(page, profile)["type"]


# ---------------------------------------------------------------------- the main keyword
def _is_brand(query: str, profile: dict | None) -> bool:
    toks = nap.name_tokens(brand(profile))
    return bool(toks) and toks <= set(_norm(query).split())


def main_keyword(page: dict, keyword_map=None, gsc_rows=None, *, profile: dict | None = None) -> tuple[str, str]:
    """(keyword, where it came from): the keyword map's main keyword for this page (COMMON_R4 contract 2), else the
    page's top Search Console search by clicks, then by impressions (never a "near me" search, a national total,
    nor the business's own name), else its H1, else its title. The source is always said."""
    url = str(page.get("url") or "")
    me = url_key(url)
    rows = keyword_map if keyword_map is not None else load_keyword_map()
    mains = [r for r in rows or [] if isinstance(r, dict) and r.get("main") and r.get("keyword")
             and r.get("target_url") and url_key(str(r["target_url"]), base=url) == me]
    if mains:
        best = max(mains, key=lambda r: float(r.get("priority") or 0))
        return str(best["keyword"]).strip(), "the keyword map"
    rows = [r for r in gsc_rows or [] if isinstance(r, dict) and r.get("query")]
    if rows and any("page" in r for r in rows):
        rows = [r for r in rows if url_key(str(r.get("page") or "")) == me]
    rows = [r for r in rows if not NEAR_ME.search(str(r["query"])) and not _is_brand(str(r["query"]), profile)]
    if rows:
        top = sorted(rows, key=lambda r: (-float(r.get("clicks") or 0), -float(r.get("impressions") or 0), str(r["query"])))[0]
        if float(top.get("clicks") or 0) > 0:
            return str(top["query"]).strip(), "Search Console, its top search by clicks (%d)" % int(float(top["clicks"]))
        return str(top["query"]).strip(), "Search Console, its top search by impressions (%d)" % int(float(top.get("impressions") or 0))
    h1 = h1s_of(page)
    if h1:
        return h1[0], "the page's H1, since no keyword map row or Search Console search names this page"
    title = title_of(page)
    if title:
        return [s for s in SEP_RX.split(title) if s.strip()][0].strip(), "the page's title, since it has no H1"
    return "", "the page has no H1 or title"


# ---------------------------------------------------------------------- mechanical rewrites
def _phrase(keyword: str, profile: dict | None = None) -> str:
    """The keyword as a title starts with it: the first letter capitalized, the service area's places and a
    trailing state written properly."""
    words = (keyword or "").split()
    if not words:
        return ""
    low = " ".join(words).lower()
    out = low
    for p in sorted(places(profile), key=len, reverse=True):
        out = re.sub(r"\b%s\b" % re.escape(p.lower()), p, out)
    w = out.split()
    if len(w) > 1 and w[-1].lower() in STATES:
        w[-1] = w[-1].upper()
    s = " ".join(w)
    return s[:1].upper() + s[1:]


def _start_share(title: str, keyword: str) -> float | None:
    m = find(title, keyword)
    return (m[0] / len(title)) if (m and title) else None


def mechanical_title(title: str, keyword: str, *, brand_name: str = "", profile: dict | None = None) -> str:
    """The title with the main keyword moved to the front and cut to TITLE_MAX characters, built only from the
    title's own parts, the keyword and the business name. '' when nothing fits."""
    segs = [s.strip() for s in SEP_RX.split(_q(title)) if s and s.strip()]
    kw = _q(keyword)
    name = _q(brand_name or brand(profile))
    lead = ""
    for s in segs:
        m = find(s, kw)
        if kw and m and m[0] == 0:
            lead = s
            break
    if not lead:
        lead = _phrase(kw, profile) if kw else (segs[0] if segs else name)
    rest = [s for s in segs if s != lead and not (kw and holds(s, kw) and len(s) <= len(lead) + 8)]
    brand_seg = [s for s in rest if name and (s.lower() == name.lower() or nap.name_similarity(s, name) >= 0.85)]
    others = [s for s in rest if s not in brand_seg]
    if not brand_seg and name and name.lower() not in lead.lower():
        brand_seg = [name]
    parts = [lead] + others + brand_seg
    while len(parts) > 1 and len(" | ".join(parts)) > TITLE_MAX:
        drop = next((i for i in range(len(parts) - 1, 0, -1) if parts[i] not in brand_seg), None)
        parts.pop(drop if drop is not None else len(parts) - 1)
    out = " | ".join(parts)
    if len(out) > TITLE_MAX:
        cut = out[:TITLE_MAX + 1]
        out = (cut[:cut.rfind(" ")] if " " in cut else cut[:TITLE_MAX]).rstrip(" |,;:-")
    if kw and _start_share(out, kw) is None:
        return ""
    return out


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.findall(r"[^.!?]+[.!?]*", text or "") if s.strip()]


def mechanical_description(desc: str, keyword: str, page: dict) -> str:
    """A meta description of DESC_MIN to DESC_MAX characters made only from the description itself and the page's
    own sentences, the one holding the keyword first. '' when the page offers no such sentences."""
    pool = _sentences(_q(desc))
    for para in page.get("paragraphs") or []:
        pool += [s for s in _sentences(_q(para)) if s not in pool]
    if not pool:
        return ""
    first = next((s for s in pool if keyword and holds(s, keyword)), pool[0])
    out = first if len(first) <= DESC_MAX else ""
    if not out:
        cut = first[:DESC_MAX - 1]
        out = (cut[:cut.rfind(" ")] if " " in cut else cut).rstrip(",;: ") + "."
    for s in pool:
        if len(out) >= DESC_MIN:
            break
        if s != first and len(out) + 1 + len(s) <= DESC_MAX:
            out = out + " " + s
    if not DESC_MIN <= len(out) <= DESC_MAX:
        return ""
    return out


# ---------------------------------------------------------------------- the checks
def _family(profile, page, siblings) -> list[dict]:
    me = url_key(page.get("url") or "")
    return [s for s in siblings or [] if isinstance(s, dict) and url_key(s.get("url") or "") != me
            and 0 < int(s.get("status") or 200) < 400 and page_type(s, profile) in ("service", "area", "situation")]


def _similarity(text: str, others: list[tuple[str, str]], plist: list[str]) -> tuple[float, str]:
    mine = pagecheck.shingles(pagecheck.masked(text, plist))
    best, who = 0.0, ""
    for url, t in others:
        if not t:
            continue
        s = pagecheck.jaccard(mine, pagecheck.shingles(pagecheck.masked(t, plist)))
        if s > best:
            best, who = s, url
    return best, who


def _reach(page: dict) -> bool:
    if int(page.get("tel_links") or 0) or page.get("phones") or int(page.get("forms") or 0) or int(page.get("mailto") or 0):
        return True
    for ln in page.get("internal") or []:
        if "contact" in (ln.get("href") or "").lower() or "contact" in (ln.get("text") or "").lower():
            return True
    return False


def _insp_findings(insp: dict, add) -> None:
    cov = str(insp.get("coverage") or "")
    verdict = str(insp.get("verdict") or "").upper()
    robots = str(insp.get("robots") or "").upper()
    if robots == "DISALLOWED":
        add("google_blocked", "fix first", "Google says robots.txt keeps it from reading this page.",
            "robots.txt: disallowed (URL Inspection)", "Allow the page in robots.txt (remove the Disallow line that covers "
            "it), then ask Google to read it again in Search Console.", "URL Inspection reads robots.txt as allowed.")
    if verdict and verdict != "PASS":
        low = cov.lower()
        if "unknown" in low:
            fix = ("Put the page in the sitemap and link to it from a page Google already shows, then ask for indexing "
                   "in Search Console (URL Inspection, Request indexing).")
        elif "crawled" in low and "not indexed" in low:
            fix = ("Google read it and chose not to show it: make the page more useful and more specific than the pages "
                   "that rank, then ask for indexing again.")
        elif "duplicate" in low or "canonical" in low:
            fix = ("Google chose %s instead: make this page clearly different, or point its canonical at the page you "
                   "want shown." % (insp.get("google_canonical") or "another page"))
        elif "discovered" in low:
            fix = "Google knows the page but has not read it yet: link to it from your strongest pages and ask for indexing."
        else:
            fix = "Fix what Search Console names for this page, then ask for indexing again."
        add("not_indexed", "fix first", "Google has not indexed this page, so it cannot show in search.",
            "%s (URL Inspection)" % (cov or verdict.lower()), fix, "URL Inspection says the page is on Google.")
    gc, uc = str(insp.get("google_canonical") or ""), str(insp.get("user_canonical") or "")
    if gc and uc and url_key(gc) != url_key(uc):
        add("google_canonical", "fix", "Google picked a different canonical from the one the page names.",
            "Google: %s; the page: %s" % (gc, uc), "Make the page you want shown the clear best match, and point the "
            "other's canonical at it.", "URL Inspection's Google canonical equals the page's own.")
    fetch = str(insp.get("page_fetch") or "").upper()
    if fetch and fetch != "SUCCESSFUL":
        # Worded without "could not": the boards read that phrase as our own check breaking (channels.classify).
        add("google_fetch", "fix", "Google's last fetch of the page did not succeed.", "page fetch: %s" % fetch.lower(),
            "Check the page loads for a crawler (no login, no error, no block on Google's user agent).",
            "URL Inspection says the fetch succeeded.")
    rich = insp.get("rich_results") or {}
    if str(rich.get("verdict") or "").upper() == "FAIL":
        add("rich_results", "fix", "Google found errors in the page's structured data.",
            "; ".join(str(x) for x in (rich.get("issues") or [])[:2]) or "rich results: fail",
            "Fix the markup errors Search Console names (Enhancements), then test the page again.",
            "URL Inspection shows no rich result errors.")


def evaluate(page: dict, profile: dict | None, *, keyword: str = "", siblings=None, rival_pages=None,
             inspection: dict | None = None, ptype: str = "") -> dict:
    """{"type", "keyword", "findings", "not_checked", "links_in", "links_out", "words"} for one page."""
    profile = profile or {}
    findings: list[dict] = []
    not_checked: list[str] = []
    url = str(page.get("url") or "")
    t = ptype or page_type(page, profile)
    kw = _q(keyword) or _q(main_keyword(page, profile=profile)[0])
    plist = places(profile)

    def add(fid, sev, what, current, suggestion, done):
        findings.append({"id": fid, "severity": sev, "what": _q(what), "current": _q(current),
                         "suggestion": _q(suggestion), "done_when": _q(done)})

    status = int(page.get("status") or 0)
    if status == 0 or status >= 400:
        add("page_status", "fix first", "The page does not load for a visitor or a search engine.",
            "; ".join(str(x) for x in page.get("issues") or []) or "HTTP %s" % status,
            "Make the address load (or redirect it to the page that replaced it, and update the links to it).",
            "The page answers HTTP 200.")
        return {"type": t, "keyword": kw, "findings": findings, "not_checked": not_checked, "links_in": None,
                "links_out": None, "words": 0}
    ranks = t in RANKING_TYPES
    if not ranks:
        kw = ""          # an about, contact or other page is not judged on a keyword
    text = text_of(page)
    words = words_of(page)
    title = title_of(page)
    name = brand(profile)
    mech = mechanical_title(title, kw, brand_name=name, profile=profile) if kw else ""

    # --- can it rank at all
    if ranks and (page.get("noindex") or page.get("noindex_header")):
        add("noindex", "fix first", "The page tells search engines not to index it, so it cannot rank.",
            'X-Robots-Tag header "%s"' % page.get("x_robots") if page.get("noindex_header") and not page.get("noindex")
            else 'robots meta tag "noindex"',
            "Remove noindex from the page (an SEO plugin setting or the page's robots meta tag), unless it should stay "
            "out of Google.", "The page carries no noindex in its HTML or its headers.")
    canon = str(page.get("canonical") or "")
    if ranks and canon and url_key(canon, base=url) != url_key(url):
        add("canonical_elsewhere", "fix first", "The page's canonical points at another address, which asks Google to "
            "rank that page instead.", "canonical: %s" % canon,
            "Point the canonical at this page's own address (%s), unless the other page is the one meant to rank." % url,
            "The canonical names this page's own address.")
    if inspection and not inspection.get("error"):
        _insp_findings(inspection, add)
    elif inspection and inspection.get("error"):
        not_checked.append("Google's index status: %s" % inspection["error"])

    # --- the title
    n_titles = page.get("title_count")
    if not title:
        add("title_missing", "fix first", "The page has no title tag.", "no title",
            ('Add the title "%s" (%d characters).' % (mech, len(mech))) if mech else
            "Add a title of 60 characters or fewer that starts with what the page offers.",
            "The page has one title of 60 characters or fewer%s." % (" with '%s' in its first half" % kw if kw else ""))
    else:
        if isinstance(n_titles, int) and n_titles > 1:
            add("title_count", "fix", "The page has %d title tags; search engines read one." % n_titles,
                "%d title tags" % n_titles, "Keep one title tag in the page's head and remove the others (a theme and an "
                "SEO plugin often both add one).", "The page has exactly one title tag.")
        if len(title) > TITLE_MAX:
            add("title_long", "fix", "The title is %d characters; Google shows about %d, so the end is cut off." % (
                len(title), TITLE_MAX), '"%s" (%d characters)' % (title, len(title)),
                ('Use "%s" (%d characters).' % (mech, len(mech))) if mech else
                "Cut it to 60 characters or fewer, the main point first.",
                "The title is %d characters or fewer%s." % (TITLE_MAX, (" and holds '%s' in its first half" % kw) if kw else ""))
        if kw:
            share = _start_share(title, kw)
            if share is None:
                add("title_keyword", "fix", "The title does not hold the page's main keyword, '%s'." % kw,
                    '"%s"' % title, ('Use "%s" (%d characters).' % (mech, len(mech))) if mech else
                    "Start the title with '%s'." % kw, "'%s' or a close form sits in the first half of the title." % kw)
            elif share > TITLE_HALF:
                add("title_keyword_late", "fix", "The main keyword sits in the second half of the title, where it counts "
                    "for less and may be cut off.", '"%s"' % title,
                    ('Use "%s" (%d characters).' % (mech, len(mech))) if mech else "Move '%s' to the front." % kw,
                    "'%s' starts in the first half of the title." % kw)

    # --- the meta description
    desc = _q(page.get("description") or "")
    if ranks:
        dm = mechanical_description(desc, kw, page)
        offer = ('Use: "%s" (%d characters, from the page\'s own copy).' % (dm, len(dm))) if dm else ""
        if not desc:
            add("description_missing", "fix", "The page has no meta description, so Google writes its own from the page.",
                "no meta description", offer or "Write one or two sentences of 70 to 160 characters that say who the "
                "page is for, where, and how to start%s." % (", with '%s' once" % kw if kw else ""),
                "A meta description of 70 to 160 characters%s." % (" holds '%s' once" % kw if kw else ""))
        else:
            if len(desc) < DESC_MIN:
                add("description_short", "fix", "The meta description is %d characters; under %d says too little to win "
                    "the click." % (len(desc), DESC_MIN), '"%s" (%d characters)' % (desc, len(desc)),
                    offer or "Add a sentence on who the page is for and how to start.",
                    "The description is %d to %d characters." % (DESC_MIN, DESC_MAX))
            elif len(desc) > DESC_MAX:
                add("description_long", "fix", "The meta description is %d characters; Google cuts it near %d." % (
                    len(desc), DESC_MAX), '"%s" (%d characters)' % (desc, len(desc)),
                    offer or "Cut it to the one or two sentences that matter most.",
                    "The description is %d to %d characters." % (DESC_MIN, DESC_MAX))
            if kw:
                n = count(desc, kw, max_gap=3)
                if n == 0:
                    add("description_keyword", "fix", "The meta description does not hold '%s' or a close form." % kw,
                        '"%s"' % desc, (offer if dm and holds(dm, kw) else "Work '%s' into it once, where it reads "
                                        "naturally." % kw), "The description holds '%s' once." % kw)
                elif n > 1:
                    add("description_keyword_repeated", "consider", "The meta description says '%s' %d times; once "
                        "reads better." % (kw, n), '"%s"' % desc, "Keep it once and use the room for what the seller "
                        "gets.", "'%s' appears once in the description." % kw)

    # --- the H1
    h1 = h1s_of(page)
    if ranks or len(h1) > 1:
        if not h1:
            add("h1_missing", "fix first", "The page has no H1, so nothing on it says plainly what it offers.", "no H1",
                "Add one H1 at the top of the copy that says what the page offers%s." % (
                    " with '%s' in it (for example: \"%s\")" % (kw, _phrase(kw, profile)) if kw else ""),
                "The page has exactly one H1%s." % (" holding '%s'" % kw if kw else ""))
        else:
            if len(h1) > 1:
                keep = next((x for x in h1 if kw and holds(x, kw)), h1[0])
                add("h1_count", "fix", "The page has %d H1 headings; one says what the page is about." % len(h1),
                    "; ".join('"%s"' % x for x in h1[:4]), "Keep \"%s\" as the only H1 and make the others H2 (or plain "
                    "text, for a logo)." % keep, "The page has exactly one H1.")
            if kw and not any(holds(x, kw) for x in h1):
                add("h1_keyword", "fix", "The H1 does not hold the page's main keyword, '%s'." % kw, '"%s"' % h1[0],
                    "Work '%s' into the H1, for example: \"%s\"." % (kw, _phrase(kw, profile)),
                    "The H1 holds '%s' or a close form." % kw)

    # --- links
    has_links = isinstance(page.get("internal"), list)
    out_n = len({url_key(ln.get("href") or "") for ln in contextual_links(page)}) if has_links else None
    in_n = links_in(page, siblings)
    if ranks and not has_links:
        not_checked.append("links from the copy: the page came from an older crawl without its links")
    if ranks and in_n is None and t != "home":
        not_checked.append("links in: no crawl of the other pages to count them from (a crawl measures it)")
    if t != "home" and ranks and in_n is not None and in_n < LINKS_IN_MIN:
        add("links_in", "fix", "No other page links to this %s from its copy, so readers and Google reach it only "
            "through the menu or the sitemap." % TYPE_WORDS[t], "0 pages link to it from their copy",
            "Link to it from a page that already talks about its topic (the internal links plan names the sentence and "
            "the words to use).", "%d or more pages link to it from their copy." % LINKS_IN_MIN)
    if in_n is not None and in_n > OVER_IN:
        add("links_in_many", "consider", "%d pages link to this one from their copy, more than %d." % (in_n, OVER_IN),
            "%d pages link in" % in_n, "Keep the links where a reader needs this page next; take out the rest.",
            "%d or fewer pages link to it from their copy." % OVER_IN)
    if out_n is not None and out_n > OVER_OUT:
        add("links_out_many", "consider", "The copy links to %d other pages, more than %d." % (out_n, OVER_OUT),
            "%d links out from the copy" % out_n, "Keep the links that help the reader next; take out the rest.",
            "%d or fewer links out from the copy." % OVER_OUT)

    # --- posts
    if t == "post":
        h2 = page.get("h2")
        if h2 is None:
            not_checked.append("question headings: the page came from an older crawl without its headings")
        elif not h2:
            add("post_no_h2", "fix", "The post has no H2 headings, so it answers no seller question by name.", "0 H2 headings",
                "Break it into the questions a seller asks, one H2 each, and answer each in the first two sentences "
                "under it.", "The post's sections sit under question H2s.")
        else:
            q = [x for x in h2 if _q(x).endswith("?") or QUESTION_START.match(_norm(x))]
            if len(q) < POST_QUESTION_SHARE * len(h2):
                plain = next((x for x in h2 if x not in q), h2[0])
                add("post_h2_questions", "consider", "Only %d of the post's %d H2s are questions a seller asks." % (
                    len(q), len(h2)), 'for example "%s"' % _q(plain), "Turn each topic H2 into the question a seller "
                    "would type, and answer it in the first two sentences under it.",
                    "Half or more of the H2s are questions (now %d of %d)." % (len(q), len(h2)))
        if out_n is not None and out_n < POST_LINKS_OUT_MIN:
            money = [s.get("url") for s in siblings or [] if isinstance(s, dict) and page_type(s, profile) in MONEY_TYPES
                     and url_key(s.get("url") or "") != url_key(url)][:2]
            add("post_links_out", "fix", "The post links to %d other page%s on the site from its copy; a post leads the "
                "reader on." % (out_n, "" if out_n == 1 else "s"), "%d links out from the copy" % out_n,
                "Link from the copy to at least %d pages that help the reader next%s." % (
                    POST_LINKS_OUT_MIN, (", for example %s" % " and ".join(money)) if money else ""),
                "%d or more links out from the copy." % POST_LINKS_OUT_MIN)
        topic = _norm(" ".join([title, kw] + h1 + list(page.get("h2") or [])))
        if page.get("tables") is not None and COMPARE_RX.search(topic) and int(page.get("tables") or 0) == 0:
            add("post_table", "consider", "The post compares options but has no table.", "0 tables",
                "Put the comparison in one table (the options in columns, what matters to a seller in rows), so the "
                "answer is easy to read and to quote.", "The post carries one table.")
        if words < POST_WORDS_MIN:
            add("thin_post", "fix", "The post is %d words, under the %d every post is written to." % (words, POST_WORDS_MIN),
                "%d words" % words, "Answer more of the questions a seller asks on this topic, with the local facts and "
                "steps that only you know.", "%d words or more." % POST_WORDS_MIN)

    # --- service, area and situation pages
    if t in ("service", "area", "situation"):
        fam = _family(profile, page, siblings)
        every = None
        for s in [page] + fam:
            f = pagecheck.local_facts(text_of(s), plist)
            keys = set(f["places"]) | set(f["process_terms"])
            every = keys if every is None else every & keys
        facts = pagecheck.local_facts(text, plist, every if fam else set())
        if facts["unique_facts"] < LOCAL_FACTS_MIN:
            add("local_substance", "fix", "The page says little that is true only for its own place or situation.",
                "%d local fact%s (numbers, places, county offices) %s" % (
                    facts["unique_facts"], "" if facts["unique_facts"] == 1 else "s",
                    "the sibling pages do not share" if fam else "on the page"),
                "Add facts that are true only here: the neighborhoods and towns you buy in, the county office or court a "
                "seller deals with, local numbers you can source. Never add a fact you cannot back up.",
                "%d or more local facts the other pages do not share." % LOCAL_FACTS_MIN)
        others = [(s.get("url") or "", text_of(s)) for s in fam]
        rivals = [(r.get("url") or "a rival's page", text_of(r)) for r in rival_pages or [] if isinstance(r, dict)]
        sim, who = _similarity(text, others + rivals, plist)
        if not others and not rivals:
            not_checked.append("the another-city test: no sibling or rival page of the same kind to compare against")
        if sim >= SIMILAR_MAX:
            add("reads_elsewhere", "fix first", "The copy would read the same for a business in another city: %d%% of "
                "its wording matches %s once place names and numbers are masked." % (round(100 * sim), who),
                "%d%% shared with %s" % (round(100 * sim), who),
                "Rewrite the sections the two pages share so each says what is true only for its own place or "
                "situation: who you help there, how the steps go there, what sellers there ask.",
                "Under %d%% shared with every other page of the same kind." % round(100 * SIMILAR_MAX))
        floor, why = MONEY_WORDS_MIN, "the thin page floor"
        rw = [int(r.get("body_words") or r.get("words") or len(pagecheck.words(text_of(r)))) for r in rival_pages or []
              if isinstance(r, dict) and text_of(r)]
        if rw:
            floor, why = int(min(rw) * RIVAL_LEVEL), "the shortest rival page (%d words), less 5%%" % min(rw)
        if words < floor:
            add("thin_money", "fix", "The page is %d words, under %s." % (words, why), "%d words" % words,
                "Answer what a seller needs before calling: what you buy, how it works, what happens to the house and "
                "the closing, in your own words and facts.", "%d words or more." % floor)
    if t in MONEY_TYPES and not int(page.get("tel_links") or 0):
        add("click_to_call", "fix", "The page has no tap-to-call link, so a seller on a phone has to copy the number.",
            "0 tap-to-call links", "Make the phone number a tap-to-call link (tel:) near the top and again at the end.",
            "The page carries a tap-to-call link.")
    if ranks and not _reach(page):
        add("no_contact", "fix", "The page shows no way to reach the business: no phone, form, email or contact link.",
            "no phone, form, email or contact link", "Add the business phone as a tap-to-call link and a short form or a "
            "link to the contact page.", "A visitor can call, write or reach the contact page from it.")

    # --- the business phone
    ours = our_phone(profile)
    if ours and isinstance(page.get("phones"), list):
        printed = [p for p in page["phones"] if p]
        if printed and ours not in printed:
            add("phone_mismatch", "fix first", "The page prints a phone that is not the business phone.",
                ", ".join(nap.pretty_phone(p) for p in printed[:3]), "Print the business phone, %s, everywhere the page "
                "shows a number (the same as the Business Profile)." % nap.pretty_phone(ours),
                "The page prints only %s." % nap.pretty_phone(ours))
        elif printed and len(set(printed) - {ours}) > 0:
            add("phone_other", "consider", "The page prints another number beside the business phone.",
                ", ".join(nap.pretty_phone(p) for p in printed if p != ours)[:80],
                "If it is a call tracking number, keep the business phone in the footer and the structured data so the "
                "name, address and phone stay the same everywhere.", "The business phone is on the page and in its markup.")

    # --- structured data says only what the page shows
    if page.get("schema_errors"):
        add("schema_parse", "fix", "A structured data block on the page does not read.", str(page["schema_errors"][0])[:160],
            "Fix the JSON in that block (Google's Rich Results Test shows where it breaks).",
            "Every structured data block reads.")
    nodes = page.get("jsonld")
    if nodes is None:
        if ranks:
            not_checked.append("structured data: the page came from an older crawl without it")
    else:
        probs = schema_ld.check(nodes, profile) if nodes else (["no LocalBusiness or Organization markup"] if t == "home" else [])
        said_phone = False
        for x in probs:
            if x.startswith("no LocalBusiness"):
                if t == "home":
                    add("schema_business", "fix", "The home page carries no LocalBusiness markup.", "no LocalBusiness markup",
                        "Add LocalBusiness markup with the business name, phone, site and service area (the schema "
                        "markup workflow builds it).", "The home page carries LocalBusiness markup.")
            elif x.startswith("the markup phone"):
                said_phone = True
                add("schema_phone", "fix first", "The structured data names a phone that is not the business phone.",
                    x, "Put the business phone, %s, in the markup." % (nap.pretty_phone(ours) or "the profile's number"),
                    "Every phone in the markup is the business phone.")
            elif "aggregateRating" in x:
                continue
            else:
                add("schema_problem", "fix", "The structured data has a problem: %s." % x, x,
                    "Fix it in the markup so it says only what the page and the profile say.", "The markup check is clean.")
        stray = [p for p in page.get("schema_phones") or [] if ours and p != ours]
        if stray and not said_phone:
            add("schema_phone", "fix first", "The structured data names a phone that is not the business phone.",
                ", ".join(nap.pretty_phone(p) for p in stray[:3]),
                "Put the business phone, %s, in the markup." % nap.pretty_phone(ours),
                "Every phone in the markup is the business phone.")
        if page.get("schema_rating"):
            add("schema_rating", "fix first", "The structured data carries rating or review markup built from the "
                "business's own testimonials; Google gives such stars nothing and counts them against its rules.",
                "aggregateRating or review markup", "Take aggregateRating and review out of the markup; keep the "
                "testimonials as plain text on the page.", "The markup carries no rating or review.")
        if page.get("faq_hidden"):
            hidden = [str(x) for x in page["faq_hidden"]]
            add("schema_faq_hidden", "fix first", "The FAQ markup holds %d question%s the page does not show; FAQ "
                "markup is only for text on the page." % (len(hidden), "" if len(hidden) == 1 else "s"),
                "; ".join('"%s"' % _q(x) for x in hidden[:3]), "Show each question and its answer on the page, or take "
                "them out of the markup.", "Every FAQ question and answer in the markup is on the page.")

    # --- images
    no_alt = int(page.get("images_no_alt") or 0)
    if no_alt:
        add("image_alt", "consider", "%d of the page's %d images have no alt text." % (no_alt, int(page.get("images") or no_alt)),
            "%d of %d images without alt text" % (no_alt, int(page.get("images") or no_alt)),
            "Describe each photo in a few plain words (for example, the front of a house we bought); give a purely "
            "decorative image an empty alt.", "Every photo has alt text.")

    # --- stuffing
    if kw:
        if NEAR_ME.search(kw):
            add("keyword_near_me", "fix", "The page's main keyword, '%s', says near me: that is a national total, never "
                "a page's target." % kw, "'%s'" % kw, "Pick the local or situation search this page should own instead "
                "(the keyword map's own row for it).", "The main keyword names a place or a situation, not near me.")
        if words >= DENSITY_MIN_WORDS:
            n = count(text, kw)
            share = n / float(max(words, 1))        # the phrase counted once each time it is said
            if share > DENSITY_MAX:
                add("keyword_stuffing", "fix", "The page says '%s' %d times in %d words (%.1f%%), which reads as "
                    "written for a search engine." % (kw, n, words, 100 * share), "%.1f%% of the words" % (100 * share),
                    "Say it where it fits (the title, the H1, the first 100 words) and use the rest of the room for what "
                    "a seller asks.", "%d%% or less of the words." % round(100 * DENSITY_MAX))
    near = len(NEAR_ME.findall(text))
    if near > NEAR_ME_MAX:
        add("near_me_repeated", "fix", "The page says near me %d times; that phrase is written for a crawler, not a "
            "seller." % near, "%d times" % near, "Name the places you buy in instead.",
            "near me appears %d time or not at all." % NEAR_ME_MAX)

    order = {s: i for i, s in enumerate(SEVERITY)}
    findings = [f for _i, f in sorted(enumerate(findings), key=lambda x: (order.get(x[1]["severity"], 9), x[0]))]
    return {"type": t, "keyword": kw, "findings": findings, "not_checked": not_checked, "links_in": in_n,
            "links_out": out_n, "words": words}


def check(page: dict, profile: dict | None, *, keyword: str = "", siblings=None, rival_pages=None,
          inspection: dict | None = None, ptype: str = "") -> list[dict]:
    """The findings for one page, fix first, then fix, then consider: each {id, severity, what, current,
    suggestion, done_when}. siblings are the site's other crawled pages (links in, the another-city test, local
    facts the others share); rival_pages are rival pages of the same kind; inspection is gsc.inspect's answer."""
    return evaluate(page, profile, keyword=keyword, siblings=siblings, rival_pages=rival_pages, inspection=inspection,
                    ptype=ptype)["findings"]


def audit(page: dict, profile: dict | None, *, keyword: str = "", keyword_map=None, gsc_rows=None, siblings=None,
          rival_pages=None, inspection: dict | None = None) -> dict:
    """The tune-up for one page: its type with the evidence, its main keyword with the source, the findings in
    order and what could not be checked."""
    cls = classify(page, profile)
    if keyword:
        kw, src = _q(keyword), "the ask"          # read as "(from the ask)"
    else:
        kw, src = main_keyword(page, keyword_map, gsc_rows, profile=profile)
    ev = evaluate(page, profile, keyword=kw, siblings=siblings, rival_pages=rival_pages, inspection=inspection,
                  ptype=cls["type"])
    return {"url": page.get("url") or "", "type": cls["type"], "type_confidence": cls["confidence"],
            "type_evidence": cls["evidence"], "keyword": kw, "keyword_source": src, "findings": ev["findings"],
            "not_checked": ev["not_checked"], "links_in": ev["links_in"], "links_out": ev["links_out"],
            "words": ev["words"]}


def top_finding(findings: list[dict]) -> dict | None:
    return findings[0] if findings else None


# ---------------------------------------------------------------------- the report
def rows(findings: list[dict], url: str = "") -> list[dict]:
    """One CSV row a finding, in order."""
    return [{"url": url, "order": i, "severity": f["severity"], "id": f["id"], "what": f["what"], "current": f["current"],
             "suggestion": f["suggestion"], "done_when": f["done_when"]} for i, f in enumerate(findings, 1)]


ROW_FIELDS = ["url", "order", "severity", "id", "what", "current", "suggestion", "done_when"]


def report(page: dict, findings: list[dict], *, ptype: str = "", evidence: str = "", keyword: str = "", source: str = "",
           not_checked=None, inspection: dict | None = None) -> str:
    """The tune-up as markdown: what the page is, its main keyword, Google's view of it, then the fixes in order."""
    url = page.get("url") or ""
    out = ["# Page tune-up: %s" % url, ""]
    if ptype:
        out.append("Type: %s%s." % (TYPE_WORDS.get(ptype, ptype), (" (%s)" % evidence) if evidence else ""))
    if keyword:
        out.append("Main keyword: '%s' (from %s)." % (keyword, source or "the ask"))
    if inspection and not inspection.get("error"):
        out.append("Google: %s%s." % (inspection.get("coverage") or inspection.get("verdict") or "no status",
                                      (", last crawled %s" % str(inspection["last_crawl"])[:10]) if inspection.get("last_crawl") else ""))
    out += ["Words: %s. Title: \"%s\"." % (words_of(page), title_of(page) or "none"), ""]
    if not findings:
        out += ["Nothing to fix on this page against the checks for its type.", ""]
    n = 0
    for sev in SEVERITY:
        group = [f for f in findings if f["severity"] == sev]
        if not group:
            continue
        out += ["## %s" % sev.capitalize(), ""]
        for f in group:
            n += 1
            out += ["%d. **%s**" % (n, f["what"]), "   Now: %s" % f["current"], "   Change: %s" % f["suggestion"],
                    "   Done when: %s" % f["done_when"], ""]
    if not_checked:
        out += ["## Not checked", ""] + ["- %s" % x for x in not_checked] + [""]
    return "\n".join(out)
