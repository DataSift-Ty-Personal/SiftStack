"""Link prospects for a local home buyer: where an honest link could come from, what it would be worth, and
who to write to.

Portable: the standard library plus `from . import aivis, nap` (the community skill local-seo-engine carries
this file). It searches nothing and sends nothing on its own: the caller passes search answers and page HTML
in, and gets prospects, scores, contacts and the fitting asset out. fetch() is the one network call, a plain
GET with an honest user agent, used by the prospect reader and the weekly link check.

The kinds, highest value first (KINDS):
  data_story        a local reporter on housing, courts or real estate, pitched a finding from the business's
                    own public-record data. The findings come only from the profile (links.data_stories, each
                    typed by the owner with its source); with none, the kind waits as "needs an asset".
  resource_page     a local "resources" or "helpful links" page on estates, probate, moving, seniors or home
                    repair help (a library, a nonprofit, a court's self-help page, an attorney's page)
  ai_citation       a page an AI answer leans on for one of our seller questions (aivis keeps the cited URLs),
                    with a route: get listed, pitch an addition, contribute, or be quoted
  partner           a local business whose clients need a house sold: estate and probate attorneys, estate
                    sale companies, senior move managers, title companies, property managers
  list_inclusion    a "best cash home buyers in <city>" list or a local directory of buyers, and pages that
                    name a competitor
  unlinked_mention  a page that prints the business's name without linking to its site
  contributor       a relevant local or topical site that takes outside articles and shows no price for posts;
                    a few a month (the playbook's contributor_per_month, 2), one useful article idea, no link asked
  podcast           a local real estate or homeowner podcast or channel that takes guests
  association       chambers, investor associations, business associations
  community         a local sponsor page: a youth league, food bank, senior center, housing or community
                    foundation that has BOTH a donate or sponsor page AND a public page listing its business
                    supporters, ranked by fit and nearness, never by authority
The last two cost money: they are a to-do for the owner with what is known, never emailed.

Links the rivals share (shared_candidates): sites that link to two or more of the three businesses above us on
the map and not to us, from DataForSEO's domain intersection, each read once (robots respected) and typed.
Every prospect carries `authority` (DataForSEO rank 0 to 100) and `spam_score` when DataForSEO is on, else None.

Google's spam policies (developers.google.com/search/docs/essentials/spam-policies) decide what a prospect may
be offered: a useful page, never money, a product, a service or a swap for a link. The screen here leaves out
sites that sell posts, link farms and spam topics, so outreach never lands on them.
"""
from __future__ import annotations

import hashlib
import html as _html
import re
import urllib.error
import urllib.request
from datetime import date
from html.parser import HTMLParser
from urllib import robotparser
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

from . import aivis, nap

KINDS = ("data_story", "resource_page", "ai_citation", "partner", "list_inclusion", "unlinked_mention",
         "contributor", "podcast", "association", "community")
SEARCH_KINDS = tuple(k for k in KINDS if k != "ai_citation")     # ai_citation comes from AI answers, not a search
PAID_KINDS = ("association", "community")            # they cost money: a to-do for the owner, never emailed
EMAIL_KINDS = tuple(k for k in KINDS if k not in PAID_KINDS)
LABEL = {"data_story": "data story for a reporter", "resource_page": "resource page",
         "ai_citation": "page AI answers cite", "partner": "referral partner", "list_inclusion": "buyers list",
         "unlinked_mention": "unlinked mention", "contributor": "contributor article", "podcast": "podcast or channel",
         "association": "association", "community": "local sponsor page"}
WEIGHT = {"data_story": 30, "resource_page": 26, "ai_citation": 25, "partner": 23, "list_inclusion": 20,
          "unlinked_mention": 18, "contributor": 16, "podcast": 15, "association": 12, "community": 10}
ROUTES = {"get_listed": "get listed", "pitch_addition": "pitch an addition", "contribute": "contribute",
          "be_quoted": "be quoted"}
SPAM_SCORE_MAX = 30          # a site whose spam score is over this is never a prospect
NOFOLLOW_MAX = 0.70          # a site whose links are more than this share nofollow passes nothing on
CITATION_MAX_AGE_DAYS = 730  # a cited page whose newest date is older than 2 years is stale
CONTRIBUTORS_A_MONTH = 2     # the playbook's contributor_per_month default
ROBOTS_UA = "SiftStack"      # the token robots.txt rules are matched against (UA below carries it)
UA = "Mozilla/5.0 (compatible; SiftStack link check)"
TIMEOUT = 15
FARM_LINKS = 150             # more outbound links than this on one page is a link farm
TEXT_KEEP = 6000             # characters of a page's text kept for the first line and its facts check
MAX_BYTES = 2_000_000

# Local businesses whose clients need a house sold: (type, search words, what the type is called).
PARTNERS = (
    ("estate_attorney", "estate planning attorney", "estate and probate attorneys"),
    ("probate_attorney", "probate attorney", "estate and probate attorneys"),
    ("estate_sale", "estate sale company", "estate sale companies"),
    ("senior_move", "senior move manager", "senior move managers"),
    ("title", "title company", "title companies"),
    ("property_manager", "property management company", "property managers"),
)
PARTNER_LABEL = {t: label for t, _w, label in PARTNERS}

# Platforms and directories: a page there has no editor to write to, and a directory listing is the citation
# audit's work, not a link prospect.
SOCIAL = {"facebook.com", "instagram.com", "youtube.com", "youtu.be", "linkedin.com", "twitter.com", "x.com",
          "tiktok.com", "pinterest.com", "reddit.com", "nextdoor.com", "threads.net", "quora.com",
          "podcasts.apple.com", "apple.com", "spotify.com", "open.spotify.com", "google.com", "maps.google.com",
          "wikipedia.org", "amazon.com", "craigslist.org", "zillow.com", "realtor.com", "redfin.com", "trulia.com"}
DIRECTORIES = {"yelp.com", "yellowpages.com", "bbb.org", "manta.com", "mapquest.com", "thumbtack.com", "angi.com",
               "homeadvisor.com", "superpages.com", "chamberofcommerce.com", "foursquare.com", "bing.com",
               "alignable.com", "maps.apple.com"}
# Domain endings that are mostly link spam; a site on one is left out of the rivals' shared links.
SPAM_TLDS = (".xyz", ".top", ".click", ".loan", ".win", ".bid", ".gq", ".tk", ".ml", ".cf", ".ga", ".party",
             ".stream", ".download", ".racing", ".faith", ".cricket", ".science", ".accountant", ".men", ".icu",
             ".buzz", ".cam", ".monster", ".sbs", ".cfd", ".lol", ".quest", ".rest")
FILE_EXT = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|zip|jpe?g|png|gif|mp3|mp4)(\?|$)", re.I)
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
SKIP_TAGS = {"script", "style", "noscript", "template", "svg"}
BLOCK_TAGS = {"p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol", "dd", "dt", "tr", "td", "th",
              "table", "section", "article", "header", "footer", "nav", "main", "aside", "blockquote", "form"}

TOPIC_RX = re.compile(
    r"\b(estates?|probate|inherit\w*|wills?|executors?|moving|movers?|relocat\w*|downsiz\w*|seniors?|elder\w*|"
    r"aging|retire\w*|assisted living|homes?|house|housing|real estate|propert(?:y|ies)|repairs?|renovat\w*|"
    r"landlords?|rentals?|tenants?|title|closing|foreclos\w*|mortgage|homeowners?)\b", re.I)
SPAM_RX = re.compile(
    r"\b(casinos?|gambling|online slots?|sports betting|poker|cbd|kratom|payday loans?|cash advance loans?|"
    r"cryptocurrency|crypto|bitcoin|forex|binary options|porn\w*|xxx|escorts?|adult (?:content|site|videos?|dating)|"
    r"viagra|cialis)\b", re.I)
SELLS_POSTS = re.compile(
    r"\b(write for us|guest post(?:ing)? (?:guidelines|policy|rules|price)|submit a guest post|accepting guest posts|"
    r"sponsored posts?|paid (?:guest )?posts?|link insertions?|niche edits?|buy (?:a )?backlinks?)\b", re.I)
PRICE_RX = re.compile(r"(\$\s?\d)|\b(price list|pricing|rates?|per post|per link|usd)\b", re.I)
NEWS_HOST = re.compile(r"(news|times|gazette|tribune|herald|journal|post|daily|sentinel|chronicle|observer|press|"
                       r"courier|dispatch|register|patch\.com|radio|public ?media|npr)", re.I)
ASSOCIATION_RX = re.compile(r"\b(association|chamber|bar|society|council|foundation|library|alliance|league|"
                            r"club|coalition|agency on aging|legal aid)\b", re.I)
EMAIL_RX = re.compile(r"(?<![\w.+-])([A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24})(?![\w-])")
ROLE_RX = re.compile(r"\b(managing editor|news director|executive director|office manager|editor|reporter|producer|"
                     r"co-host|host|owner|founder|president|director|attorney|partner|manager|librarian|"
                     r"coordinator|webmaster|marketing|broker|paralegal)\b", re.I)
NAME_ROLE_RX = re.compile(r"([A-Z][a-z]+(?:\s+[A-Z]\.)?(?:\s+[A-Z][a-zA-Z'-]+){1,2})\s*,\s*([A-Za-z ]{3,40})[:\s,-]*$")
NOT_NAME = {"contact", "us", "email", "e-mail", "phone", "office", "call", "our", "the", "estate", "planning", "law",
            "firm", "group", "home", "page", "about", "send", "mail", "fax", "tel", "info", "news", "staff", "team",
            "county", "city", "library", "court", "services", "real", "title", "company"}
ROLE_LOCALS = {"info", "office", "contact", "hello", "admin", "team", "support", "news", "newsroom", "tips",
               "editor", "editors", "podcast", "booking", "media", "press", "marketing", "help"}
PLACEHOLDER_LOCALS = {"your", "yourname", "you", "name", "email", "user", "username", "someone", "firstname",
                      "first.last", "john.doe", "jane.doe", "test"}
PLACEHOLDER_DOMAINS = {"domain.com", "email.com", "yourdomain.com", "yoursite.com", "website.com", "company.com",
                       "sentry.io", "wixpress.com", "sentry-next.wixpress.com"}
IMAGE_TAIL = re.compile(r"\.(png|jpe?g|gif|webp|svg|bmp)$", re.I)
WANT_ROLE = {"data_story": ("editor", "reporter", "news director", "managing editor"),
             "resource_page": ("librarian", "coordinator", "webmaster", "director", "executive director", "editor"),
             "partner": ("attorney", "partner", "owner", "founder", "president", "director", "office manager", "manager"),
             "list_inclusion": ("editor", "owner", "founder", "webmaster"),
             "unlinked_mention": ("editor", "webmaster", "owner", "reporter"),
             "ai_citation": ("editor", "webmaster", "owner", "reporter", "director", "librarian"),
             "contributor": ("editor", "managing editor", "owner", "founder", "director", "marketing"),
             "podcast": ("host", "co-host", "producer", "owner", "founder")}

# What a page carrying a link to a rival is, and what a sponsor or contributor site must show.
PAID_PLACEMENT_RX = re.compile(r"\b(sponsored (?:posts?|content|articles?|listings?)|advertorials?|paid (?:placements?|"
                               r"listings?|posts?)|featured listings?|promoted (?:posts?|listings?))\b", re.I)
SPONSOR_PAGE_RX = re.compile(r"\b(our sponsors|thank you to our sponsors|sponsors|sponsored by|our supporters|"
                             r"supporters|donors|community partners|business partners|corporate partners|sponsorship)\b",
                             re.I)
LIST_RX = re.compile(r"\b(best|top \d+|\d+ best|directory|list of|members|member directory|companies|buyers)\b", re.I)
RESOURCE_RX = re.compile(r"\b(resources?|helpful links|useful links|links|guides?)\b", re.I)
PARTNER_RX = re.compile(r"\b(attorneys?|law (?:firm|office|group)|estate sales?|senior move\w*|move managers?|"
                        r"title (?:company|agency)|property management)\b", re.I)
LIKELY_RX = re.compile(r"\b(sponsors?|partners?|resources?|links|members?|directory|supporters|donors|thank)\b", re.I)
DONATE_RX = re.compile(r"\b(donat\w*|give now|ways to give|giving|become a sponsor|sponsor(?:ship)? (?:opportunit\w*|"
                       r"levels?|packages?|form|info\w*)|sponsor us|support us|partner with us|corporate giving)\b", re.I)
DONATE_PATH = re.compile(r"/(donat\w*|give|giving|ways-to-give|become-a-sponsor|sponsorships?|sponsor-us|support-us|"
                         r"partner-with-us)(?:[/?#.]|$)", re.I)
SUPPORTERS_RX = re.compile(r"\b(our sponsors|sponsors|our supporters|supporters|our partners|community partners|"
                           r"business partners|corporate partners|our donors|donors|sponsor wall|honor roll|"
                           r"thank you to our)\b", re.I)
SUPPORTERS_PATH = re.compile(r"/(sponsors|our-sponsors|supporters|our-supporters|partners|our-partners|"
                             r"community-partners|donors|our-donors)(?:[/?#.]|$)", re.I)
THANKS_RX = re.compile(r"\b(thank you to our|thanks to our|our sponsors|our supporters|our partners|supported by|"
                       r"sponsored by|made possible by)\b", re.I)
CONTRIB_RX = re.compile(r"\b(write for us|become a contributor|contribute an article|contributor guidelines|"
                        r"submission guidelines|submit (?:an? )?(?:article|story|post)|guest contributors?|"
                        r"contributing writers?|accepting (?:articles|submissions|contributors)|pitch us)\b", re.I)
PAID_POST_RX = re.compile(r"\b(sponsored posts?|paid (?:guest )?posts?|link insertions?|niche edits?|"
                          r"buy (?:a )?backlinks?|guest post (?:prices?|fees?|rates?))\b", re.I)
POST_PRICE_RX = re.compile(r"(\$\s?\d[\d,]*(?:\.\d\d)?)|\b(price list|pricing|per post|per link|post fees?|"
                           r"placement fees?|publishing fees?|submission fees?|guest post (?:fees?|rates?|prices?))\b",
                           re.I)
# Who a sponsor page fits: (what, points, words). Housing and seniors fit a home buyer best.
FIT = (("housing", 8, re.compile(r"\b(housing|homeless\w*|shelters?|habitat|home repairs?|homeowners?)\b", re.I)),
       ("seniors", 8, re.compile(r"\b(seniors?|older adults|aging|elder\w*|retire\w*|meals on wheels)\b", re.I)),
       ("families", 5, re.compile(r"\b(famil(?:y|ies)|children|kids|youth|students?|schools?|food banks?|pantr(?:y|ies))\b",
                                  re.I)),
       ("neighborhoods", 5, re.compile(r"\b(neighborhoods?|neighbors|civic|residents)\b", re.I)))
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"), 1)}
ISO_DATE_RX = re.compile(r"(?:datePublished|dateModified|dateCreated|article:published_time|article:modified_time|"
                         r"og:updated_time|datetime|last-modified)[\"']?\s*(?::|=|content=)\s*[\"']?(\d{4})-(\d{2})-(\d{2})",
                         re.I)
TEXT_DATE_RX = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),?\s+(20\d{2})\b")
BARE_ISO_RX = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
RANK_MARK_RX = re.compile(r"^\s*(?:#\s*)?(?:no\.?\s*)?1\s*[.):\-]?\s+(?=\S)", re.I)


# ---------------------------------------------------------------------- places and the business
def places(profile: dict) -> dict:
    """The service area as the searches use it: cities, counties ("Knox County"), the state's name."""
    area = (profile or {}).get("service_area") or {}
    b = (profile or {}).get("business") or {}
    cities = [str(c).strip() for c in area.get("cities") or [] if str(c or "").strip()]
    home_city = str(((b.get("address") or {}).get("city")) or "").strip()
    if home_city and home_city not in cities:
        cities.insert(0, home_city)
    counties = []
    for c in area.get("counties") or []:
        c = str(c or "").strip()
        if c:
            counties.append(c if c.lower().endswith(" county") else "%s County" % c)
    st = str(area.get("state") or (b.get("address") or {}).get("state") or "").strip()
    hoods = [str(h).strip() for h in area.get("neighborhoods") or [] if str(h or "").strip()]
    return {"cities": cities, "counties": counties, "state": st, "state_name": aivis.STATE_NAMES.get(st.upper(), st),
            "neighborhoods": hoods, "city": cities[0] if cities else "", "county": counties[0] if counties else ""}


def place_words(profile: dict) -> list[str]:
    """Every place name a page or a domain may carry, lowercase: cities, counties with and without the word."""
    pl = places(profile)
    out = []
    for c in pl["counties"]:
        out += [c.lower(), c[:-7].strip().lower()]
    out += [x.lower() for x in pl["cities"] + pl["neighborhoods"]]
    seen, keep = set(), []
    for x in out:
        if x and x not in seen:
            seen.add(x)
            keep.append(x)
    return keep


def our_domain(profile: dict) -> str:
    return nap.domain(str(((profile or {}).get("business") or {}).get("site") or ""))


def business_name(profile: dict) -> str:
    return str(((profile or {}).get("business") or {}).get("name") or "").strip()


def same_site(a: str, b: str) -> bool:
    """One site: the same host, or one a subdomain of the other."""
    a, b = (a or "").lower(), (b or "").lower()
    return bool(a and b) and (a == b or a.endswith("." + b) or b.endswith("." + a))


def competitor_names(competitors) -> list[str]:
    out = []
    for c in competitors or []:
        n = str(c.get("name") or "") if isinstance(c, dict) else str(c or "")
        n = n.strip()
        if n and not looks_like_url(n) and n not in out:
            out.append(n)
    return out


def competitor_domains(competitors) -> list[str]:
    out = []
    for c in competitors or []:
        raw = ""
        if isinstance(c, dict):
            raw = str(c.get("site") or c.get("website") or c.get("url") or "")
        elif looks_like_url(str(c or "")):
            raw = str(c)
        d = nap.domain(raw) if raw else ""
        if d and d not in out:
            out.append(d)
    return out


def looks_like_url(text: str) -> bool:
    t = (text or "").strip().lower()
    return t.startswith(("http://", "https://", "www.")) or bool(re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?", t))


# ---------------------------------------------------------------------- the searches
def queries(profile: dict, kinds=None, *, competitors=None) -> list[dict]:
    """The Google searches for each kind ({"kind", "q"}, and "partner" for a partner search), 2 to 6 a kind,
    built from the service area. Ordered round robin by kind, highest value first, so a run that stops at its
    search limit still covers every kind. competitors defaults to the profile's own list. Every kind but
    ai_citation is searched (SEARCH_KINDS): the pages AI answers cite come from the AI visibility check."""
    pl = places(profile)
    city = pl["city"] or pl["county"] or pl["state_name"]
    county = pl["county"] or city
    state = pl["state_name"] or pl["state"]
    name = business_name(profile)
    dom = our_domain(profile)
    comps = competitor_names(competitors if competitors is not None else (profile or {}).get("competitors"))
    want = [k for k in (kinds or SEARCH_KINDS) if k in SEARCH_KINDS]
    per: dict[str, list[dict]] = {}

    def add(kind: str, q: str, **extra) -> None:
        q = " ".join(q.split())
        if q and all(x["q"] != q for x in per.get(kind, [])):
            per.setdefault(kind, []).append(dict({"kind": kind, "q": q}, **extra))

    if "data_story" in want:
        add("data_story", "%s real estate news reporter" % city)
        add("data_story", "%s housing market news" % county)
        add("data_story", "%s courts news reporter" % county)
    if "resource_page" in want:
        add("resource_page", '"%s" probate resources' % county)
        add("resource_page", '%s estate planning "helpful links"' % city)
        add("resource_page", "%s senior resources moving downsizing" % city)
        add("resource_page", "%s home repair assistance resources" % county)
        add("resource_page", "intitle:resources %s seniors" % city)
        add("resource_page", "%s court self-help probate" % county)
    if "partner" in want:
        for ptype, words, _label in PARTNERS:
            add("partner", "%s %s" % (city, words), partner=ptype)
    if "list_inclusion" in want:
        add("list_inclusion", "best cash home buyers in %s" % city)
        add("list_inclusion", "we buy houses companies %s list" % city)
        for c in comps[:2]:
            add("list_inclusion", '"%s" %s' % (c, city))
    if "unlinked_mention" in want and name:
        add("unlinked_mention", '"%s"%s' % (name, (" -site:%s" % dom) if dom else ""))
        add("unlinked_mention", '"%s" %s' % (name, city))
    if "podcast" in want:
        add("podcast", "%s real estate podcast" % city)
        add("podcast", "%s real estate podcast guests" % state)
        add("podcast", "%s homeowner podcast" % city)
    if "association" in want:
        add("association", "%s chamber of commerce" % city)
        add("association", "%s real estate investors association REIA" % city)
        add("association", "%s business association" % county)
    if "contributor" in want:
        add("contributor", 'estate planning "write for us" %s' % state)
        add("contributor", 'senior living "write for us" %s' % state)
        add("contributor", 'real estate "become a contributor" %s' % city)
        add("contributor", 'probate "contribute an article" %s' % state)
        add("contributor", 'landlord "write for us" %s' % state)
        add("contributor", '%s homeowners "contribute an article"' % city)
    if "community" in want:
        # Local groups that thank their business supporters in public: youth leagues, food banks, senior centers,
        # housing and community foundations, United Way partners (checked for both pages by sponsor_pages()).
        add("community", "%s youth sports league sponsors" % city)
        add("community", "%s food bank sponsors" % county)
        add("community", "%s senior center sponsors" % city)
        add("community", "%s community foundation donors" % county)
        add("community", "%s housing nonprofit sponsors" % city)
        add("community", "United Way of %s partners" % county)
    out: list[dict] = []
    longest = max([len(v) for v in per.values()] or [0])
    for i in range(longest):
        for k in SEARCH_KINDS:
            rows = per.get(k) or []
            if i < len(rows):
                out.append(rows[i])
    return out


def search_location(profile: dict) -> str:
    """The searcher's place in SerpApi's form: "Knoxville, Tennessee, United States"."""
    return aivis.location_of(profile or {})


# ---------------------------------------------------------------------- pages
class Page(HTMLParser):
    """What the link work reads off a page: its title, first headings, plain text, and every link with its rel
    and its words."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.h1: list[str] = []
        self.anchors: list[dict] = []
        self.entries: list[str] = []         # h2, h3 and list items in page order (a ranked list's entries)
        self.dates: list[str] = []           # dates the page states in its tags (meta, <time datetime>)
        self._parts: list[str] = []
        self._stack: list[str] = []
        self._skip = 0
        self._a: dict | None = None
        self._entry: int | None = None

    def _meta(self, attrs) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
        if key in ("article:published_time", "article:modified_time", "og:updated_time", "date", "last-modified",
                   "dc.date", "datepublished", "datemodified") and a.get("content"):
            self.dates.append(a["content"][:40])

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            self._meta(attrs)
        if tag in BLOCK_TAGS:
            self._parts.append("\n")          # a block's edge: the page's lines (blocks) split here, text does not
        if tag in VOID:
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag in SKIP_TAGS:
            self._skip += 1
        if tag == "a":
            self._a = {"href": a.get("href", "").strip(), "rel": a.get("rel", "").strip().lower(), "text": ""}
            self.anchors.append(self._a)
        if tag == "time" and a.get("datetime"):
            self.dates.append(a["datetime"][:40])
        if tag in ("h2", "h3", "li") and not self._skip and len(self.entries) < 120:
            self.entries.append("")
            self._entry = len(self.entries) - 1
        self._stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag == "meta":
            self._meta(attrs)
        if tag == "a":
            a = {k.lower(): (v or "") for k, v in attrs}
            self.anchors.append({"href": a.get("href", "").strip(), "rel": a.get("rel", "").strip().lower(), "text": ""})

    def handle_endtag(self, tag):
        if tag in BLOCK_TAGS:
            self._parts.append("\n")
        if tag in SKIP_TAGS and self._skip:
            self._skip -= 1
        if tag == "a":
            self._a = None
        if tag in ("h2", "h3", "li"):
            self._entry = None
        if tag in self._stack:
            while self._stack and self._stack.pop() != tag:
                pass

    def handle_data(self, data):
        if self._skip:
            return
        t = " ".join(data.split())
        if not t:
            return
        if "title" in self._stack:
            if len(self.title) < 300:
                self.title = (self.title + " " + t).strip()
            return
        if "h1" in self._stack and len(self.h1) < 5:
            self.h1.append(t)
        if self._a is not None and len(self._a["text"]) < 200:
            self._a["text"] = (self._a["text"] + " " + t).strip()
        if self._entry is not None and len(self.entries[self._entry]) < 200:
            self.entries[self._entry] = (self.entries[self._entry] + " " + t).strip()
        self._parts.append(t)

    @property
    def text(self) -> str:
        return re.sub(r"\s+", " ", " ".join(self._parts)).strip()

    @property
    def blocks(self) -> list[str]:
        """The page's text a block at a time (a heading, a paragraph, a list item), so a sentence quoted from it
        never runs on from the heading above it."""
        return [b for b in (re.sub(r"\s+", " ", x).strip() for x in " ".join(self._parts).split("\n")) if b]


def parse(html: str) -> Page:
    p = Page()
    try:
        p.feed(html or "")
        p.close()
    except Exception:  # noqa: BLE001  (a broken page still yields what was read)
        pass
    return p


def _page(html_or_page) -> Page:
    return html_or_page if isinstance(html_or_page, Page) else parse(str(html_or_page or ""))


def rel_of(rel: str) -> str:
    """The one rel value the link check records: sponsored, ugc, nofollow, or none."""
    tokens = set(str(rel or "").lower().split())
    for r in ("sponsored", "ugc", "nofollow"):
        if r in tokens:
            return r
    return "none"


def _join(base: str, href: str, *, frag: bool = True) -> str:
    """A link's full address, or "" when the page wrote one Python cannot read (live 2026-12-08: an href holding a
    template placeholder in brackets, "http://[site:url-brief]/...", raised inside urljoin and ended a paid link
    sweep)."""
    try:
        u = urljoin(base, href)
        u = urldefrag(u)[0] if frag else u
        urlsplit(u)
    except ValueError:
        return ""
    return u


def outbound(html_or_page, base_url: str) -> int:
    """How many distinct pages on other sites the page links to."""
    page = _page(html_or_page)
    host = nap.domain(base_url)
    seen = set()
    for a in page.anchors:
        href = a.get("href") or ""
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "sms:")):
            continue
        u = _join(base_url, href)
        if not u:
            continue
        d = nap.domain(u)
        if d and not same_site(d, host):
            seen.add(u.rstrip("/"))
    return len(seen)


def links_to(html_or_page, base_url: str, domain: str) -> list[dict]:
    """Every link on the page to a site (its subdomains included): {"href", "rel", "rel_raw", "anchor"}."""
    page = _page(html_or_page)
    out = []
    for a in page.anchors:
        href = a.get("href") or ""
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "sms:")):
            continue
        u = _join(base_url, href, frag=False)
        if not u:
            continue
        if same_site(nap.domain(u), domain):
            out.append({"href": u, "rel": rel_of(a.get("rel", "")), "rel_raw": a.get("rel", ""),
                        "anchor": (a.get("text") or "")[:120]})
    return out


def find_link(html_or_page, base_url: str, domain: str) -> dict | None:
    """The page's best link to the site, or None: a followed link before a qualified one, then the first."""
    found = links_to(html_or_page, base_url, domain)
    if not found:
        return None
    return sorted(found, key=lambda x: (x["rel"] != "none", found.index(x)))[0]


def contact_page(html_or_page, base_url: str) -> str:
    """The site's own contact page (else its about page), as linked from this page, or ''."""
    page = _page(html_or_page)
    host = nap.domain(base_url)
    best = ("", 9)
    for a in page.anchors:
        href = a.get("href") or ""
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        u = _join(base_url, href)
        if not u:
            continue
        if not same_site(nap.domain(u), host) or FILE_EXT.search(u):
            continue
        words = ("%s %s" % (a.get("text") or "", u)).lower()
        rank = 0 if "contact" in words else (1 if "about" in words or "staff" in words or "team" in words else 9)
        if rank < best[1] and u.rstrip("/") != base_url.rstrip("/"):
            best = (u, rank)
    return best[0]


def _valid_email(addr: str, own: str = "") -> bool:
    a = (addr or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,24}", a):
        return False
    local, _, dom = a.partition("@")
    if IMAGE_TAIL.search(a) or "@2x" in a or local in PLACEHOLDER_LOCALS or dom in PLACEHOLDER_DOMAINS:
        return False
    return not (own and same_site(dom, own))


def _role_near(before: str, after: str, local: str) -> str:
    """A shared inbox by its name (info@, office@), else a role printed right beside the address, never across
    another address."""
    if local in ROLE_LOCALS:
        return "shared inbox"
    after = EMAIL_RX.split(after)[0]
    m = list(ROLE_RX.finditer(before[-60:])) or list(ROLE_RX.finditer(after[:40]))
    return m[-1].group(1).lower() if m else ""


def _name_near(before: str) -> str:
    """A person's name printed right before an address with a role beside it ("Jane Sample, Editor: ..."), or ''."""
    m = NAME_ROLE_RX.search(before[-90:])
    if not m or not ROLE_RX.search(m.group(2)):
        return ""
    words = m.group(1).split()
    while words and words[0].strip(".,").lower() in NOT_NAME:      # "Contact Pat Sample" is Pat Sample
        words = words[1:]
    return _person(" ".join(words))


def _person(text: str) -> str:
    """The text when it reads as a person's name (two or three capitalized words, no business words), else ''."""
    t = " ".join(str(text or "").split())
    words = t.split(" ")
    if not 2 <= len(words) <= 4 or "@" in t:
        return ""
    if any(w.strip(".,").lower() in NOT_NAME for w in words):
        return ""
    if not all(re.fullmatch(r"[A-Z][a-zA-Z'.-]*", w) for w in words):
        return ""
    return t


def contacts_from(html: str, base_url: str, *, own_domain: str = "") -> list[dict]:
    """Every address the page itself prints (a mailto link or the text), each {"email", "name" (when printed
    beside it), "role", "source_url"}. Never a guessed pattern: an address the page does not show is not here."""
    page = parse(html)
    out: list[dict] = []
    seen: set[str] = set()

    def keep(addr: str, name: str, role: str) -> None:
        a = addr.strip().strip(".").lower()
        if a in seen or not _valid_email(a, own_domain):
            return
        seen.add(a)
        out.append({"email": a, "name": name, "role": role, "source_url": base_url})

    for a in page.anchors:
        href = a.get("href") or ""
        if href.lower().startswith("mailto:"):
            addr = unquote(href[7:].split("?")[0]).split(",")[0].strip()
            local = addr.split("@")[0].lower()
            name = _person(a.get("text") or "")
            keep(addr, name, "shared inbox" if local in ROLE_LOCALS else "")
    text = page.text
    for m in EMAIL_RX.finditer(text):
        before, after = text[max(0, m.start() - 120):m.start()], text[m.end():m.end() + 60]
        prev = list(EMAIL_RX.finditer(before))
        if prev:                                        # what sits beside an earlier address is that one's
            before = before[prev[-1].end():]
        local = m.group(1).split("@")[0].lower()
        role = _role_near(before, after, local)
        name = _name_near(before)
        a = m.group(1).strip().strip(".").lower()
        if a in seen:
            for c in out:
                if c["email"] == a:
                    c["name"] = c["name"] or name
                    c["role"] = c["role"] or role
            continue
        keep(a, name, role)
    return out


def best_contact(contacts: list[dict], kind: str) -> dict | None:
    """One person per site: a named person whose role fits the kind, then any named person, then an address whose
    role fits, then a shared inbox, then any address; one printed on the page itself before one from its contact
    page."""
    if not contacts:
        return None
    want = WANT_ROLE.get(kind, ())

    def rank(c: dict) -> tuple:
        named = bool(c.get("name"))
        fits = any(w == (c.get("role") or "") for w in want)
        level = 0 if (named and fits) else 1 if named else 2 if fits else 3 if c.get("role") == "shared inbox" else 4
        return (level, 0 if c.get("on_page", True) else 1, contacts.index(c))
    return sorted(contacts, key=rank)[0]


# ---------------------------------------------------------------------- prospects
def prospect_id(url: str) -> str:
    u = urldefrag(str(url or "").strip())[0].rstrip("/").lower()
    return "lp_" + hashlib.sha1(u.encode("utf-8")).hexdigest()[:10]


def _norm_url(url: str) -> str:
    return urldefrag(str(url or "").strip())[0].rstrip("/")


def excluded_domain(domain: str, profile: dict, competitors=()) -> str:
    """Why a site is never a prospect, by its domain alone, or ''."""
    d = (domain or "").lower()
    if not d:
        return "no web address"
    own = our_domain(profile)
    if own and same_site(d, own):
        return "our own site"
    for u in ((profile or {}).get("business") or {}).get("same_as") or []:
        if nap.domain(str(u)) and same_site(d, nap.domain(str(u))) and nap.domain(str(u)) not in SOCIAL:
            return "our own profile elsewhere"
    if any(same_site(d, s) for s in SOCIAL):
        return "a social network or platform page, with no editor to write to"
    if any(same_site(d, s) for s in DIRECTORIES):
        return "a directory listing (the citation audit's work), not a page with an editor"
    if any(same_site(d, c) for c in competitor_domains(competitors)):
        return "a competitor's own site"
    return ""


def candidates(answers, profile: dict, *, competitors=()) -> tuple[list[dict], list[dict]]:
    """Prospects from Google answers ([(query, answer)]): one per page, the highest-value kind kept when a page
    came back for two. Returns (prospects to read, pages dropped before reading with the reason)."""
    keep: dict[str, dict] = {}
    dropped: list[dict] = []
    for q, ans in answers or []:
        for i, r in enumerate((ans or {}).get("organic_results") or []):
            url = _norm_url(r.get("link") or "")
            if not url.startswith(("http://", "https://")):
                continue
            dom = nap.domain(url)
            why = excluded_domain(dom, profile, competitors)
            if not why and FILE_EXT.search(url):
                why = "a file, not a page"
            row = {"id": prospect_id(url), "kind": q.get("kind", ""), "partner": q.get("partner", ""),
                   "query": q.get("q", ""), "url": url, "domain": dom, "title": str(r.get("title") or "")[:200],
                   "snippet": str(r.get("snippet") or "")[:400], "position": int(r.get("position") or i + 1),
                   "page_title": "", "h1": "", "text": "", "outbound": None, "fetched": False, "status": 0,
                   "contacts": [], "contact": None, "already_links": [], "excluded": why, "score": 0, "parts": {},
                   "asset": None, "needs": "", "source": "search", "authority": None, "spam_score": None}
            if why:
                if all(d["url"] != url for d in dropped):
                    dropped.append(row)
                continue
            have = keep.get(url)
            if have is None or WEIGHT.get(row["kind"], 0) > WEIGHT.get(have["kind"], 0):
                keep[url] = row
    rows = sorted(keep.values(), key=lambda p: (-WEIGHT.get(p["kind"], 0), p["position"]))
    return rows, dropped


def screen(p: dict, html: str, profile: dict, *, status: int = 200, final_url: str = "", competitors=()) -> dict:
    """Read one fetched page into its prospect: title, headings, a slice of its text, outbound links, the links
    it already has to us, the addresses it prints, and the reason it is left out (or '')."""
    p["fetched"] = True
    p["status"] = int(status or 0)
    url = final_url or p.get("url") or ""
    if final_url and _norm_url(final_url) != _norm_url(p.get("url", "")):
        p["final_url"] = final_url
    if p["status"] >= 400 or p["status"] == 0:
        p["excluded"] = p.get("excluded") or ("the page did not load (status %d)" % p["status"] if p["status"]
                                              else "the page did not answer")
        return p
    page = parse(html)
    text = page.text
    p["page_title"] = page.title[:200]
    p["h1"] = (page.h1[0] if page.h1 else "")[:200]
    p["text"] = text[:TEXT_KEEP]
    p["outbound"] = outbound(page, url)
    own = our_domain(profile)
    p["already_links"] = links_to(page, url, own) if own else []
    p["contacts"] = contacts_from(html, url, own_domain=own)
    if not p.get("excluded"):
        p["excluded"] = exclusion(p, profile, competitors=competitors, full_text=text)
    return p


def exclusion(p: dict, profile: dict, *, competitors=(), full_text: str = "") -> str:
    """Why a read prospect is left out, or ''. "already links" is the best news, not a prospect."""
    dom = nap.domain(p.get("final_url") or p.get("url") or "")
    why = excluded_domain(dom, profile, competitors)
    if why:
        return why
    spam = p.get("spam_score")
    if isinstance(spam, (int, float)) and not isinstance(spam, bool) and spam > SPAM_SCORE_MAX:
        return "spam score %d (over %d)" % (spam, SPAM_SCORE_MAX)
    head = " ".join([p.get("title") or "", p.get("snippet") or "", p.get("page_title") or "", p.get("url") or ""])
    body = full_text or p.get("text") or ""
    spam_head = SPAM_RX.search(head)
    spam_body = [m.group(0).lower() for m in SPAM_RX.finditer(body)]
    if spam_head or len(spam_body) >= 2:
        return "spam topics on the page (%s)" % ((spam_head.group(0) if spam_head else spam_body[0]).lower())
    if p.get("kind") == "contributor":
        # "write for us" is the point of a contributor page; it is left out only for a price near it or paid posts.
        why = contributor_problem(p, body)
        if why:
            return why
    else:
        sells = SELLS_POSTS.search(head + " " + body)
        if sells and PRICE_RX.search(body):
            return 'it sells posts or links ("%s" with prices)' % sells.group(0).lower()
    if (p.get("outbound") or 0) > FARM_LINKS:
        return "a link farm (%d outbound links)" % p["outbound"]
    if p.get("already_links"):
        return "already links"
    if p.get("kind") == "unlinked_mention":
        name = business_name(profile).lower()
        if name and name not in " ".join(body.lower().split()):
            return "the page does not print the business's name"
    return ""


def score(p: dict, profile: dict) -> dict:
    """0 to 100, with its parts: local (a service-area place on the page or in the domain; a local .gov or
    .org), topic (estate, probate, moving, senior and home words), the kind's weight, authority, and fewer
    outbound links. Authority is the DataForSEO rank (0 to 100, a fifth of it counted) when the prospect carries
    one, else the hints that need no paid tool (.gov, .edu, a news outlet, an established association). A local
    sponsor page (community) is ranked by fit and nearness only, never by authority: an authority floor would
    drop the youth league a home buyer wants."""
    if p.get("kind") == "community":
        return sponsor_score(p, profile)
    dom = nap.domain(p.get("final_url") or p.get("url") or "")
    head = " ".join([p.get("title") or "", p.get("snippet") or "", p.get("page_title") or "", p.get("h1") or ""]).lower()
    body = (p.get("text") or "").lower()
    words = place_words(profile)
    local = 0
    if any(w in head or w in body[:4000] for w in words):
        local += 10
    dom_flat = dom.replace("-", "").replace(".", " ")
    if any(w.replace(" ", "") in dom_flat.replace(" ", "") for w in words if len(w) >= 4):
        local += 5
        if dom.endswith((".gov", ".us", ".org")):
            local += 10
    topic_head = {m.group(1).lower().rstrip("s") for m in TOPIC_RX.finditer(head)}
    topic_body = {m.group(1).lower().rstrip("s") for m in TOPIC_RX.finditer(body[:TEXT_KEEP])} - topic_head
    topic = min(20, 5 * len(topic_head) + len(topic_body))
    kind = WEIGHT.get(p.get("kind", ""), 10)
    rank_known = known_number(p.get("authority"))
    if rank_known is not None:
        authority = max(0, min(20, int(round(rank_known / 5.0))))
    elif dom.endswith(".gov") or ".gov." in dom or re.search(r"\.(state|co|ci)\.[a-z]{2}\.us$", dom):
        authority = 20
    elif dom.endswith(".edu"):
        authority = 16
    elif NEWS_HOST.search(dom) or p.get("kind") == "data_story":
        authority = 14
    elif dom.endswith(".org") and (ASSOCIATION_RX.search(head) or ASSOCIATION_RX.search(dom.replace(".", " "))):
        authority = 12
    elif dom.endswith(".org"):
        authority = 8
    else:
        authority = 4
    n = p.get("outbound")
    links_part = 2 if n is None else (5 if n <= 25 else 3 if n <= 60 else 1 if n <= FARM_LINKS else 0)
    parts = {"local": min(25, local), "topic": topic, "kind": kind, "authority": authority, "outbound": links_part}
    excluded = p.get("excluded") or ""
    return {"score": min(100, sum(parts.values())), "parts": parts, "excluded": excluded}


def why_line(p: dict) -> str:
    """The short reason a prospect sits where it does, for the CSV and the answer."""
    if p.get("excluded"):
        return p["excluded"]
    bits = []
    parts = p.get("parts") or {}
    if parts.get("local", 0) >= 15:
        bits.append("local")
    elif parts.get("local", 0) >= 10:
        bits.append("names the area")
    if p.get("kind") == "community":
        if p.get("fit"):
            bits.append("fits %s" % " and ".join(p["fit"][:2]))
    elif parts.get("topic", 0) >= 10:
        bits.append("on topic")
    rank_known = known_number(p.get("authority"))
    if p.get("kind") == "community":
        pass                                  # a sponsor page is never judged by authority
    elif rank_known is not None:
        bits.append("authority %d of 100" % rank_known)
    elif parts.get("authority", 0) >= 16:
        bits.append("government or school site")
    elif parts.get("authority", 0) >= 12:
        bits.append("news outlet or association")
    if p.get("rivals"):
        bits.append("links to %s" % and_list(p["rivals"][:3]))
    if p.get("route"):
        bits.append("route: %s" % ROUTES.get(p["route"], p["route"]))
    if p.get("kind") in PAID_KINDS:
        bits.append("costs money, the owner's call")
    elif not p.get("contact"):
        bits.append("no address printed")
    if p.get("needs"):
        bits.append("needs an asset")
    return ", ".join(bits) or LABEL.get(p.get("kind", ""), "")


def and_list(words) -> str:
    """Names as a sentence says them: "A", "A and B", "A, B and C"."""
    w = [str(x) for x in words or [] if str(x or "").strip()]
    return w[0] if len(w) == 1 else "%s and %s" % (", ".join(w[:-1]), w[-1]) if w else ""


def known_number(value) -> float | None:
    """A number DataForSEO gave (0 is a number), else None: True and False are not ranks."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def data_word(value) -> str:
    """A rank or spam score as a person reads it: the number, or "no data" when DataForSEO gave none."""
    n = known_number(value)
    return "no data" if n is None else "%d" % n


def _site_key(p: dict) -> tuple:
    """A site that already links to us anywhere is kept as that (it is never pitched); else the best workable page."""
    ex = p.get("excluded") or ""
    return (0 if ex == "already links" else 1 if not ex else 2, -int(p.get("score") or 0))


def per_domain(prospects: list[dict]) -> list[dict]:
    """One prospect per site (a page that already links to us first, then one not left out, then the highest
    score), with one person to write to."""
    best: dict[str, dict] = {}
    for p in prospects:
        d = p.get("domain") or ""
        cur = best.get(d)
        if cur is None or _site_key(p) < _site_key(cur):
            best[d] = p
    out = []
    for p in best.values():
        p["contact"] = best_contact(p.get("contacts") or [], p.get("kind", ""))
        out.append(p)
    return out


def rank(prospects: list[dict]) -> list[dict]:
    """Ranked: the ones that can be worked first (not left out), highest score first; each gets its rank."""
    rows = sorted(prospects, key=lambda p: (1 if p.get("excluded") else 0, -int(p.get("score") or 0),
                                            -WEIGHT.get(p.get("kind", ""), 0), p.get("domain") or ""))
    for i, p in enumerate(rows, 1):
        p["rank"] = i
    return rows


# ---------------------------------------------------------------------- assets
def site_asset(profile: dict) -> dict | None:
    """The business's own site as the asset a buyers list or an unlinked mention points to."""
    b = (profile or {}).get("business") or {}
    site = str(b.get("site") or "").strip()
    if not site:
        return None
    return {"url": site, "title": business_name(profile) or nap.domain(site), "kind": "page", "topics": [],
            "avatar": "general", "published": ""}


def data_assets(profile: dict) -> list[dict]:
    """The owner's typed findings (links.data_stories) as data assets; one without a URL, a finding or a source
    is left out, because a reporter is never pitched a number nobody can trace."""
    out = []
    for d in ((profile or {}).get("links") or {}).get("data_stories") or []:
        if not isinstance(d, dict):
            continue
        url, finding, source = (str(d.get(k) or "").strip() for k in ("url", "finding", "source"))
        if url.startswith(("http://", "https://")) and finding and source:
            out.append({"url": url, "title": str(d.get("title") or finding)[:140], "kind": "data", "finding": finding,
                        "source": source, "topics": [str(t).lower() for t in d.get("topics") or []],
                        "avatar": "general", "published": str(d.get("published") or "")})
    return out


def profile_assets(profile: dict) -> list[dict]:
    """The owner's own list of published pages (links.assets), each with a live URL and a title."""
    out = []
    for a in ((profile or {}).get("links") or {}).get("assets") or []:
        if isinstance(a, dict) and str(a.get("url") or "").startswith(("http://", "https://")) and a.get("title"):
            out.append({"url": str(a["url"]).strip(), "title": str(a["title"]).strip()[:140],
                        "kind": str(a.get("kind") or "guide"), "topics": [str(t).lower() for t in a.get("topics") or []],
                        "avatar": str(a.get("avatar") or "general"), "published": str(a.get("published") or "")})
    return out


def merge_assets(*lists) -> list[dict]:
    """One list, one entry per URL, the first seen kept."""
    out, seen = [], set()
    for lst in lists:
        for a in lst or []:
            u = _norm_url(a.get("url") or "")
            if u and u not in seen:
                seen.add(u)
                out.append(a)
    return out


AVATAR_FOR = {"estate_attorney": "inherited", "probate_attorney": "inherited", "estate_sale": "inherited",
              "senior_move": "moving", "property_manager": "landlord", "title": "general"}
PAGE_AVATAR = (("inherited", re.compile(r"\b(probate|estates?|inherit\w*|wills?|executors?|passed away|death)\b", re.I)),
               ("moving", re.compile(r"\b(seniors?|moving|downsiz\w*|assisted living|relocat\w*|aging)\b", re.I)),
               ("repairs", re.compile(r"\b(repairs?|renovat\w*|home improvement|weatheriz\w*)\b", re.I)),
               ("landlord", re.compile(r"\b(landlords?|rentals?|tenants?|property management)\b", re.I)))


def _avatar_of(p: dict) -> str:
    if p.get("kind") == "partner":
        return AVATAR_FOR.get(p.get("partner", ""), "general")
    if p.get("avatar") and p.get("avatar") != "general":
        return str(p["avatar"])           # a page an AI answer cited for one avatar's question
    head = " ".join([p.get("title") or "", p.get("page_title") or "", p.get("snippet") or "", p.get("query") or ""])
    for avatar, rx in PAGE_AVATAR:
        if rx.search(head):
            return avatar
    return "general"


def match_asset(p: dict, assets: list[dict], profile: dict) -> tuple[dict | None, str]:
    """(the asset to offer, '') or (None, the asset that would fit, in words). Never a stretch: a page about
    probate is offered a guide about inherited houses, not whatever is newest."""
    kind = p.get("kind", "")
    route = p.get("route") or ""
    if kind in PAID_KINDS:
        return None, ""
    if kind in ("list_inclusion", "unlinked_mention") or (kind == "ai_citation" and route == "get_listed"):
        a = site_asset(profile)
        return (a, "") if a else (None, "the business's own site (business.site in the profile)")
    if kind == "data_story":
        found = data_assets(profile)
        if found:
            return found[0], ""
        return None, needed_line(p, profile)
    avatar = _avatar_of(p)
    head = " ".join([p.get("title") or "", p.get("page_title") or "", p.get("snippet") or "", p.get("h1") or ""]).lower()
    best, best_score = None, 0
    for a in assets or []:
        if not str(a.get("url") or "").startswith(("http://", "https://")) or a.get("kind") == "data":
            continue
        s = 0
        if avatar != "general" and a.get("avatar") == avatar:
            s += 3
        s += sum(1 for t in a.get("topics") or [] if t and str(t).lower() in head)
        if kind == "podcast" and a.get("kind") == "video":
            s += 2
        if kind == "partner" and avatar == "general" and a.get("kind") in ("guide", "page"):
            s += 1
        if kind == "contributor" and a.get("kind") in ("guide", "page", "post", "video"):
            s += 1                       # any page the business wrote is a fair sample of how it explains things
        if s > best_score:
            best, best_score = a, s
    if best is not None:
        return best, ""
    return None, needed_line(p, profile)


def needed_line(p: dict, profile: dict) -> str:
    """The asset that would unlock a waiting prospect, in words."""
    pl = places(profile)
    city = pl["city"] or pl["county"] or "your area"
    county = pl["county"] or city
    kind = p.get("kind", "")
    if kind == "data_story":
        return ("a finding from your own public-record data, typed into the profile with its source "
                "(links.data_stories), for example probate filings by month in %s from the court's public index" % county)
    if kind == "podcast":
        return "a short video or guide that shows how you explain selling a house as-is"
    if kind == "contributor":
        return "one page you wrote that shows how you explain selling a house (a guide or a video post), as a sample"
    avatar = _avatar_of(p)
    if kind == "partner":
        return {"inherited": "a guide for families with a house in an estate (for example selling a house during "
                             "probate in %s)" % county,
                "moving": "a guide on selling a parent's house when they move to assisted living",
                "landlord": "a guide for landlords selling a rental with tenants in place",
                }.get(avatar, "a plain guide on how a cash sale of a house closes, step by step")
    return {"inherited": "a plain guide on what to do with a house after a parent dies, for families in %s" % city,
            "moving": "a plain guide on selling a house when a senior moves or downsizes in %s" % city,
            "repairs": "a plain guide on selling a house that needs repairs, as-is, in %s" % city,
            "landlord": "a plain guide for landlords selling a rental in %s" % city,
            }.get(avatar, "a plain local guide on selling a house as-is in %s" % city)


# ---------------------------------------------------------------------- a prospect from a source that is not a search
def new_prospect(url: str, kind: str, **extra) -> dict:
    """A prospect row in the shape candidates() makes, for a page found another way (the rivals' shared links,
    the pages AI answers cite)."""
    u = _norm_url(url)
    row = {"id": prospect_id(u), "kind": kind, "partner": "", "query": "", "url": u, "domain": nap.domain(u),
           "title": "", "snippet": "", "position": 1, "page_title": "", "h1": "", "text": "", "outbound": None,
           "fetched": False, "status": 0, "contacts": [], "contact": None, "already_links": [], "excluded": "",
           "score": 0, "parts": {}, "asset": None, "needs": "", "source": "search", "authority": None,
           "spam_score": None}
    row.update(extra)
    return row


def set_authority(rows: list[dict], ranks: dict | None, spam: dict | None) -> int:
    """Each row's authority and spam score from DataForSEO's bulk answers ({domain: n}); a domain the answers
    leave out keeps None ("no data"). Returns how many rows got a rank."""
    ranks, spam = ranks or {}, spam or {}

    def look(table: dict, d: str):
        if d in table:
            return table[d]
        return next((v for k, v in table.items() if same_site(nap.domain(str(k)), d)), None)
    n = 0
    for r in rows:
        d = r.get("domain") or ""
        a, s = look(ranks, d), look(spam, d)
        if known_number(a) is not None:
            r["authority"] = int(known_number(a))
            n += 1
        if known_number(s) is not None:
            r["spam_score"] = int(known_number(s))
    return n


# ---------------------------------------------------------------------- robots.txt
def robots_allows(url: str, fetch_fn=None, cache: dict | None = None) -> tuple[bool, str]:
    """(may the page be read, why not). The site's robots.txt is read once a run (cache, keyed by scheme and
    host) through fetch_fn (default fetch). RFC 9309: a robots.txt that answers is obeyed for our token
    (ROBOTS_UA) and the "*" group; a 4xx means there are no rules; no answer or a 5xx means nothing on that site
    is read."""
    parts = urlsplit(str(url or ""))
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return False, "not a web address"
    key = "%s://%s" % (parts.scheme, parts.netloc.lower())
    cache = cache if cache is not None else {}
    if key not in cache:
        status, text, _final = (fetch_fn or fetch)(key + "/robots.txt")
        status = int(status or 0)
        if 200 <= status < 300:
            rp = robotparser.RobotFileParser()
            rp.parse((text or "").splitlines())
            cache[key] = rp
        elif 400 <= status < 500:
            cache[key] = True
        else:
            cache[key] = False
    rule = cache[key]
    if rule is True:
        return True, ""
    if rule is False:
        return False, "the site's robots.txt did not answer, so its pages were not read"
    if rule.can_fetch(ROBOTS_UA, url):
        return True, ""
    return False, "the site's robots.txt asks automated readers to stay off this page"


def polite_fetch(url: str, fetch_fn=None, cache: dict | None = None) -> tuple[int, str, str, str]:
    """(status, html, final url, why it was not read): fetch() behind robots_allows(). A page robots.txt keeps
    us off is status 0 with the reason."""
    ok, why = robots_allows(url, fetch_fn, cache)
    if not ok:
        return 0, "", url, why
    status, body, final = (fetch_fn or fetch)(url)
    return int(status or 0), body or "", final or url, ""


def is_robots_url(url: str) -> bool:
    return urlsplit(str(url or "")).path == "/robots.txt"


# ---------------------------------------------------------------------- dates on a page
def page_dates(html: str, page: Page | None = None) -> list[date]:
    """Every full date a page states: in its tags (meta, <time>, structured data) and in its words ("March 3,
    2026", "2026-03-03"). A bare year is never counted (a footer's copyright year is not the page's date)."""
    raw = html or ""
    pg = page or parse(raw)
    found = list(ISO_DATE_RX.findall(raw))
    for s in pg.dates:
        m = BARE_ISO_RX.search(s)
        if m:
            found.append(m.groups())
    for mon, d, y in TEXT_DATE_RX.findall(pg.text):
        found.append((y, MONTHS[mon.lower()[:3]], d))
    found += BARE_ISO_RX.findall(pg.text)
    out = []
    for y, m, d in found:
        try:
            out.append(date(int(y), int(m), int(d)))
        except ValueError:
            continue
    return out


def newest_date(html: str, today: date, page: Page | None = None) -> date | None:
    """The newest date a page states, never one more than a month ahead (an event's date is not the page's)."""
    dates = [d for d in page_dates(html, page) if (d - today).days <= 31]
    return max(dates) if dates else None


# ---------------------------------------------------------------------- links the rivals share
def rival_sites(rivals) -> list[dict]:
    """The rivals that have a website, at most three, each once: {"name", "domain"}."""
    out: list[dict] = []
    for r in rivals or []:
        if isinstance(r, dict):
            name = str(r.get("name") or "").strip()
            d = nap.domain(str(r.get("domain") or r.get("website") or r.get("site") or r.get("url") or ""))
        else:
            name = ""
            d = nap.domain(str(r)) if looks_like_url(str(r or "")) else ""
        if d and all(not same_site(d, x["domain"]) for x in out):
            out.append({"name": name or d, "domain": d})
    return out[:3]


def rival_pairs(rivals) -> list[tuple[str, str]]:
    """Each pair of rival sites, for one domain intersection each (three rivals: three pairs)."""
    sites = [r["domain"] for r in rival_sites(rivals)]
    return [(a, b) for i, a in enumerate(sites) for b in sites[i + 1:]]


def shared_candidates(pair_rows, rivals, profile: dict, *, competitors=()) -> tuple[list[dict], list[dict], list[dict]]:
    """Sites that link to at least two rivals and not to us, from DataForSEO's domain intersection answers per pair
    ([((a, b), rows)], each row {"domain", "rank", "spam_score", "backlinks": {rival: n}}): (prospects to read,
    directories two rivals use, sites left out with the reason). A rival with a count of 0 in a row does not
    count; a count the answer did not give does, since the intersection itself is the evidence. The answers
    leave out every site that links to us (exclude_targets)."""
    sites = rival_sites(rivals)
    name_of = {r["domain"]: r["name"] for r in sites}
    rival_doms = [r["domain"] for r in sites]
    merged: dict[str, dict] = {}
    for pair, rows in pair_rows or []:
        pair = tuple(nap.domain(str(x)) for x in pair)
        for row in rows or []:
            d = nap.domain(str((row or {}).get("domain") or ""))
            if not d:
                continue
            e = merged.setdefault(d, {"domain": d, "links_to": set(), "backlinks": {}, "authority": None,
                                      "spam_score": None, "nofollow_share": None})
            counts = row.get("backlinks") or {}
            if not counts:
                e["links_to"].update(pair)
            for k, n in counts.items():
                rd = next((x for x in pair if same_site(nap.domain(str(k)), x)), "")
                if rd and (n is None or (known_number(n) or 0) > 0):
                    e["links_to"].add(rd)
                    e["backlinks"][rd] = n
            for src, dst in (("rank", "authority"), ("spam_score", "spam_score"), ("nofollow_share", "nofollow_share")):
                v = known_number(row.get(src))
                if v is not None:
                    e[dst] = v if e[dst] is None else max(e[dst], v)
    keep, dirs, dropped = [], [], []
    own = our_domain(profile)
    for d, e in sorted(merged.items(), key=lambda kv: (-len(kv[1]["links_to"]), kv[0])):
        row = new_prospect("https://%s/" % d, "", source="rivals",
                           rivals=[name_of.get(x, x) for x in rival_doms if x in e["links_to"]],
                           rival_domains=[x for x in rival_doms if x in e["links_to"]], backlinks=e["backlinks"],
                           authority=None if e["authority"] is None else int(e["authority"]),
                           spam_score=None if e["spam_score"] is None else int(e["spam_score"]),
                           nofollow_share=e["nofollow_share"], evidence={})
        why = ""
        spam, nof = known_number(e["spam_score"]), known_number(e["nofollow_share"])
        if len(e["links_to"]) < 2:
            why = "links to only one rival"
        elif own and same_site(d, own):
            why = "our own site"
        elif any(same_site(d, x) for x in rival_doms) or any(same_site(d, c) for c in competitor_domains(competitors)):
            why = "a rival's own site"
        elif any(same_site(d, s) for s in SOCIAL):
            why = "a social network or platform page, with no editor to write to"
        elif any(same_site(d, s) for s in DIRECTORIES):
            dirs.append(row)
            continue
        elif spam is not None and spam > SPAM_SCORE_MAX:
            why = "spam score %d (over %d)" % (spam, SPAM_SCORE_MAX)
        elif nof is not None and nof > NOFOLLOW_MAX:
            why = "%d%% of its links are nofollow (over %d%%)" % (round(nof * 100), round(NOFOLLOW_MAX * 100))
        elif d.endswith(SPAM_TLDS):
            why = "a spammy domain ending (.%s)" % d.rsplit(".", 1)[-1]
        elif SPAM_RX.search(d.replace("-", " ").replace(".", " ")):
            why = "spam topics in its name"
        if why:
            row["excluded"] = why
            dropped.append(row)
            continue
        keep.append(row)
    keep.sort(key=lambda r: (-len(r["rival_domains"]), -(r["authority"] or 0), r["domain"]))
    return keep, dirs, dropped


def find_rival_link(html_or_page, base_url: str, rival_domains) -> dict | None:
    """The page's link to the first rival it links to: {"rival", "href", "rel", "rel_raw", "anchor"}, or None."""
    for rd in rival_domains or []:
        hit = find_link(html_or_page, base_url, rd)
        if hit:
            return dict(hit, rival=rd)
    return None


def likely_pages(html_or_page, base_url: str, limit: int = 2) -> list[str]:
    """Same-site pages a sponsor, partner or resource list may sit on, by their link words or address."""
    page = _page(html_or_page)
    host = nap.domain(base_url)
    out: list[str] = []
    for a in page.anchors:
        href = a.get("href") or ""
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "sms:")):
            continue
        u = _join(base_url, href)
        if not u:
            continue
        if not same_site(nap.domain(u), host) or _norm_url(u) == _norm_url(base_url) or FILE_EXT.search(u):
            continue
        words = (a.get("text") or "") + " " + urlsplit(u).path.replace("-", " ").replace("/", " ")
        if LIKELY_RX.search(words) and u not in out:
            out.append(u)
        if len(out) >= limit:
            break
    return out


def type_shared(p: dict, html: str, *, rel: str = "", link_words: str = "") -> tuple[str, str]:
    """(the kind, '') for a site that links to the rivals, typed from the page that carries the link (or its home
    page): sponsorship (community, the owner's to-do), news (data_story), association, a local list
    (list_inclusion), a resource page, a referral partner. ('', why) when it is skipped: a paid placement always
    says why, and a page that shows no kind is left for a person."""
    page = parse(html)
    head = " ".join([p.get("page_title") or page.title or "", " ".join(page.h1[:2]),
                     urlsplit(p.get("evidence_page") or p.get("url") or "").path.replace("-", " ").replace("/", " ")])
    text = page.text
    if rel == "sponsored":
        return "", "a paid placement (its link to a rival is marked sponsored)"
    sells = SELLS_POSTS.search(head + " " + text)
    if sells and PRICE_RX.search(text):
        return "", 'a paid placement (it sells posts or links: "%s" with prices)' % sells.group(0).lower()
    paid = PAID_PLACEMENT_RX.search(head) or PAID_PLACEMENT_RX.search(link_words or "")
    if paid:
        return "", 'a paid placement ("%s")' % paid.group(0).lower()
    dom = p.get("domain") or ""
    if SPONSOR_PAGE_RX.search(head) or SPONSOR_PAGE_RX.search(link_words or ""):
        return "community", ""
    if NEWS_HOST.search(dom):
        return "data_story", ""
    if ASSOCIATION_RX.search(head) or ASSOCIATION_RX.search(dom.replace(".", " ").replace("-", " ")):
        return "association", ""
    if LIST_RX.search(head):
        return "list_inclusion", ""
    if RESOURCE_RX.search(head):
        return "resource_page", ""
    if PARTNER_RX.search(head + " " + text[:2000]):
        return "partner", ""
    return "", "could not tell what kind of site this is from its pages (for a person to look at)"


# ---------------------------------------------------------------------- local sponsor pages
def sitemap_urls(xml: str, limit: int = 800) -> list[str]:
    """The page addresses a sitemap lists (<loc>), in order, at most limit."""
    out: list[str] = []
    for m in re.finditer(r"<loc>\s*([^<\s]+)\s*</loc>", xml or "", re.I):
        u = _html.unescape(m.group(1).strip())
        if u.startswith(("http://", "https://")) and u not in out:
            out.append(u)
        if len(out) >= limit:
            break
    return out


def sponsor_pages(home_html: str, home_url: str, sitemap=None) -> dict:
    """{"donate", "supporters"}: a group's donate or sponsor page and its public page of business supporters
    (each a URL or ''), from the home page's own links and the sitemap's addresses, same site only."""
    host = nap.domain(home_url)
    found: list[tuple[str, str]] = []
    for a in parse(home_html).anchors:
        href = a.get("href") or ""
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "sms:")):
            continue
        u = _join(home_url, href)
        if not u:
            continue
        if same_site(nap.domain(u), host):
            found.append((u, a.get("text") or ""))
    found += [(u, "") for u in sitemap or [] if same_site(nap.domain(u), host)]
    donate = supporters = ""
    for u, words in found:
        path = urlsplit(u).path or "/"
        if not supporters and (SUPPORTERS_PATH.search(path) or (words and SUPPORTERS_RX.search(words)
                                                                 and not DONATE_RX.search(words))):
            supporters = u
        if not donate and (DONATE_PATH.search(path) or (words and DONATE_RX.search(words))):
            donate = u
    return {"donate": donate, "supporters": supporters}


def supporters_listed(html: str, url: str) -> bool:
    """Does the page list the businesses that support the group: three or more links to other sites, or a
    thank-you to its sponsors, supporters or partners in its words?"""
    page = parse(html)
    return outbound(page, url) >= 3 or bool(THANKS_RX.search(page.text))


def sponsor_verdict(found: dict, supporters_ok: bool | None) -> str:
    """Why a group is left out, or '': it needs BOTH a donate or sponsor page AND a public page listing the
    businesses that support it (supporters_ok: that page read and listing them; None when it was not read)."""
    if not found.get("donate") and not found.get("supporters"):
        return "no donate or sponsor page and no public list of business supporters"
    if not found.get("donate"):
        return "no donate or sponsor page"
    if not found.get("supporters"):
        return "no public page listing its business supporters"
    if supporters_ok is False:
        return "its supporters page lists no businesses"
    if supporters_ok is None:
        return "its supporters page was not read (the run's page limit)"
    return ""


def sponsor_fit(p: dict) -> list[str]:
    """What a group serves that fits a home buyer: housing, seniors, families, neighborhoods."""
    head = " ".join([p.get(k) or "" for k in ("title", "snippet", "page_title", "h1")])
    body = (p.get("text") or "")[:TEXT_KEEP]
    return [what for what, _pts, rx in FIT if rx.search(head) or rx.search(body)]


def nearness(p: dict, profile: dict) -> tuple[int, str]:
    """(points 0 to 25, the place it names): the business's own city first, then another city or neighborhood it
    serves, then its county, then only the state."""
    pl = places(profile)
    hay = " ".join([p.get("title") or "", p.get("snippet") or "", p.get("page_title") or "", p.get("h1") or "",
                    (p.get("text") or "")[:4000]]).lower()
    flat = nap.domain(p.get("final_url") or p.get("url") or "").replace("-", "").replace(".", "")

    def seen(w: str) -> bool:
        w = (w or "").lower().strip()
        return bool(w) and (re.search(r"\b%s\b" % re.escape(w), hay) is not None
                            or (len(w) >= 4 and w.replace(" ", "") in flat))
    if pl["city"] and seen(pl["city"]):
        return 25, pl["city"]
    for c in pl["cities"][1:] + pl["neighborhoods"]:
        if seen(c):
            return 20, c
    for c in pl["counties"]:
        if seen(c) or seen(c[:-7]):
            return 15, c
    if pl["state_name"] and seen(pl["state_name"]):
        return 3, pl["state_name"]
    return 0, ""


def sponsor_score(p: dict, profile: dict) -> dict:
    """A local sponsor page's score: nearness (local, up to 25), fit (topic, up to 20) and the kind's weight;
    authority and outbound links count for nothing here."""
    near, where = nearness(p, profile)
    fit = sponsor_fit(p)
    fit_pts = min(20, sum(pts for what, pts, _rx in FIT if what in fit))
    parts = {"local": near, "topic": fit_pts, "kind": WEIGHT["community"], "authority": 0, "outbound": 0}
    return {"score": min(100, sum(parts.values())), "parts": parts, "excluded": p.get("excluded") or "",
            "fit": fit, "near": where}


# ---------------------------------------------------------------------- contributor articles
def contributor_problem(p: dict, text: str) -> str:
    """Why a contributor site is left out, or '': it must say it takes outside articles, show no price for posts
    (paid or sponsored posts, or a price near its "write for us"), and be about something a seller reads."""
    head = " ".join([p.get("title") or "", p.get("snippet") or "", p.get("page_title") or "", p.get("h1") or ""])
    body = text or ""
    hay = head + " " + body
    if not CONTRIB_RX.search(hay):
        return "it does not say it takes outside articles"
    paid = PAID_POST_RX.search(hay)
    if paid:
        return 'it sells posts ("%s")' % paid.group(0).lower()
    for m in CONTRIB_RX.finditer(body):
        near = body[max(0, m.start() - 300): m.end() + 300]
        price = POST_PRICE_RX.search(near)
        if price:
            return 'it shows a price for posts ("%s" near "%s")' % (price.group(0).lower(), m.group(0).lower())
    topics = {x.group(1).lower().rstrip("s") for x in TOPIC_RX.finditer(hay[:TEXT_KEEP])}
    if len(topics) < 2:
        return "nothing on it a seller would read (it is not about homes, estates, moving or seniors)"
    return ""


def cap_contributors(rows: list[dict], *, taken, cap: int = CONTRIBUTORS_A_MONTH) -> list[str]:
    """Hold the contributor sites past this month's cap (the playbook's contributor_per_month), best score first;
    a site already counted this month (taken) stays. Returns the sites newly counted this month."""
    taken = [str(x) for x in taken or []]
    new: list[str] = []
    ready = [r for r in rows if r.get("kind") == "contributor" and not r.get("excluded")]
    for r in sorted(ready, key=lambda r: -int(r.get("score") or 0)):
        d = r.get("domain") or ""
        if d in taken or d in new:
            continue
        if len(taken) + len(new) < max(0, int(cap)):
            new.append(d)
        else:
            r["excluded"] = ("waits for next month: %d contributor site%s a month (the playbook's "
                             "contributor_per_month)" % (cap, "" if cap == 1 else "s"))
    return new


IDEAS = {
    "inherited": "what a family can expect when they sell an inherited house as is in {county}, step by step",
    "moving": "how to sell a parent's house in {city} when they move to assisted living or a smaller place",
    "repairs": "how to sell a house in {city} that needs repairs, as is, and what to ask any buyer first",
    "landlord": "how a landlord in {city} can sell a rental with tenants in place",
    "general": "the questions a homeowner in {city} should ask before selling a house as is to any buyer",
}


def pick_fact(facts, avatar: str = "general") -> str:
    """One fact from the business brief a pitch may state (no question, no link, under 160 characters), one that
    fits the page's subject first; '' when the brief gives none."""
    ok = []
    for f in facts or []:
        t = " ".join(str(f or "").replace(chr(0x2014), ", ").replace(chr(0x2013), ", ").split()).strip()
        if not t or "?" in t or "http" in t.lower() or "www." in t.lower() or len(t) > 160:
            continue
        ok.append(t if t.endswith((".", "!")) else t + ".")
    if not ok:
        return ""
    rx = dict(PAGE_AVATAR).get(avatar)
    return next((t for t in ok if rx is not None and rx.search(t)), ok[0])


def text_avatar(text: str) -> str:
    """The seller a page's own words are most about (the avatar whose words it prints most), else general."""
    best, most = "general", 0
    for avatar, rx in PAGE_AVATAR:
        n = sum(1 for w in rx.findall(text or "") if w.lower() != "will")     # "we will" is not a will
        if n > most:
            best, most = avatar, n
    return best


def article_idea(p: dict, profile: dict, facts=()) -> str:
    """One genuinely useful article idea for a contributor pitch: the seller question an AI-cited page answers,
    else a topic that fits what the site writes about (its own words first, then its title and the search that
    found it), and a fact from the business's own work when the brief gives one."""
    pl = places(profile)
    city = pl["city"] or pl["county"] or "your area"
    county = pl["county"] or city
    avatar = p.get("avatar") if p.get("avatar") in IDEAS and p.get("avatar") != "general" else ""
    avatar = avatar or text_avatar(" ".join([p.get("page_title") or "", p.get("h1") or "", p.get("text") or ""]))
    if avatar == "general":
        avatar = _avatar_of(p)
    q = " ".join(str(p.get("question") or "").split()).rstrip("?").strip()
    if q:
        idea = 'a plain answer to "%s"' % (q[:1].lower() + q[1:])
    else:
        idea = IDEAS.get(avatar, IDEAS["general"]).format(city=city, county=county)
    fact = pick_fact(facts, avatar)
    return ("%s. From our own work: %s" % (idea, fact)) if fact else idea + "."


# ---------------------------------------------------------------------- pages AI answers cite
def citation_candidates(cited, profile: dict, *, competitors=()) -> tuple[list[dict], list[dict], list[dict]]:
    """Prospects from the pages AI answers cite (aivis summary "cited_pages": each {"url", "count", "prompts",
    "avatars", "engines"}): (prospects to read, directories AI answers cite, pages left out with the reason).
    Our own pages, a rival's and a social site are never prospects; a directory is the citation audit's work."""
    keep, dirs, dropped, seen = [], [], [], set()
    for c in cited or []:
        url = _norm_url(str((c or {}).get("url") or ""))
        if not url.startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        dom = nap.domain(url)
        prompts = [str(x) for x in (c.get("prompts") or []) if x]
        avatars = [str(x) for x in (c.get("avatars") or []) if x] or ["general"]
        row = new_prospect(url, "ai_citation", source="ai answers", question=prompts[0] if prompts else "",
                           questions=prompts[:5], avatar=avatars[0], engines=list(c.get("engines") or [])[:4],
                           cited_count=int(c.get("count") or 1), route="")
        if any(same_site(dom, s) for s in DIRECTORIES):
            row["route"] = "get_listed"
            dirs.append(row)
            continue
        why = excluded_domain(dom, profile, competitors)
        if not why and FILE_EXT.search(url):
            why = "a file, not a page"
        if why:
            row["excluded"] = "a rival's own site" if why == "a competitor's own site" else why
            dropped.append(row)
            continue
        keep.append(row)
    keep.sort(key=lambda r: -r["cited_count"])
    return keep, dirs, dropped


def _brands(page: Page, p: dict) -> tuple[str, list[str]]:
    """What a site calls itself: (its name from its title after a separator, its domain's own labels)."""
    t = " ".join((page.title or p.get("page_title") or "").split())
    parts = [x.strip() for x in re.split(r"\s+(?:\||::|-|:)\s+", t) if x.strip()] if t else []
    title_brand = nap.name_key(parts[-1]) if len(parts) > 1 and 1 <= len(parts[-1].split()) <= 6 else ""
    labels = [x for x in (p.get("domain") or "").split(".")[:-1]
              if len(x) >= 5 and x not in ("example", "blog", "news", "online", "local")]
    return title_brand, labels


def self_ranked(html_or_page, p: dict) -> str:
    """The first entry of a ranked list when it names the page's own business, else '': a list that ranks its own
    author first is an ad, not a list to ask to join."""
    page = _page(html_or_page)
    head = " ".join([page.title or p.get("page_title") or "", " ".join(page.h1[:2])])
    if not re.search(r"\b(best|top|list|companies|buyers|options|alternatives|reviews?)\b", head, re.I):
        return ""
    entries = [e for e in page.entries if e and len(e) <= 160]
    if not entries:
        return ""
    first = next((e for e in entries if RANK_MARK_RX.match(e)), entries[0])
    name = re.split(r"\s[-|:]\s|:\s", RANK_MARK_RX.sub("", first, count=1))[0].strip()
    ek = nap.name_key(name)
    ec = ek.replace(" ", "")
    if len(ec) < 4:
        return ""
    title_brand, labels = _brands(page, p)
    if title_brand and len(title_brand) >= 5 and (title_brand in ek or (len(ek) >= 5 and ek in title_brand)):
        return name
    for lab in labels:
        lab = lab.replace("-", "")
        if (len(lab) >= 6 and lab in ec) or (len(ec) >= 6 and ec in lab) or nap.name_similarity(name, lab) >= 0.85:
            return name
    return ""


def names_us(text: str, profile: dict) -> str:
    """The sentence on a page that names the business (its name or its site), in the page's own words, or ''."""
    own = our_domain(profile)
    nk = nap.name_key(business_name(profile))
    for s in re.split(r"(?<=[.!?])\s+|\n+", text or ""):
        low = s.lower()
        if (own and own in low) or (nk and len(nk) >= 6 and nk in nap.name_key(s)):
            return " ".join(s.split())[:240]
    return ""


def citation_route(p: dict, html_or_page) -> str:
    """How a cited page could carry us: contribute (it takes outside articles), be quoted (a news piece), get
    listed (a list or directory page), else pitch an addition (a resource or guide page)."""
    page = _page(html_or_page)
    head = " ".join([p.get("page_title") or page.title or "", " ".join(page.h1[:2])])
    text = page.text
    if CONTRIB_RX.search(text) and not PAID_POST_RX.search(text):
        return "contribute"
    if NEWS_HOST.search(p.get("domain") or ""):
        return "be_quoted"
    if LIST_RX.search(head):
        return "get_listed"
    return "pitch_addition"


def citation_screen(p: dict, html: str, profile: dict, *, today: date) -> dict:
    """After screen(): a cited page's route, the newest date it states, and the reasons it is not pitched: a list
    that ranks its own author first, or a page whose newest date is more than 2 years old. A page that already
    names us without linking (screen() has left out one that links) is asked for the link instead (Ty,
    2026-12-08): it becomes an unlinked mention with route ask_for_link, the page's own words kept in on_it. AI
    answers already cite the page, so its age does not matter for that ask."""
    if not p.get("fetched") or int(p.get("status") or 0) >= 400 or not html:
        return p
    page = parse(html)
    newest = newest_date(html, today, page)
    p["newest_date"] = newest.isoformat() if newest else ""
    p["route"] = citation_route(p, page)
    quote = names_us("\n".join(page.blocks), profile)
    if quote:
        p["on_it"] = quote
    if p.get("excluded"):
        return p
    first = self_ranked(page, p)
    if first:
        p["excluded"] = 'a list that ranks its own author first ("%s")' % first[:80]
        return p
    if quote:
        p["kind"], p["route"], p["cited_mention"] = "unlinked_mention", "ask_for_link", True
        return p
    if newest and (today - newest).days > CITATION_MAX_AGE_DAYS:
        p["excluded"] = "stale: the newest date on the page is %s, more than 2 years old" % newest.isoformat()
    return p


# ---------------------------------------------------------------------- the one network call
def fetch(url: str, timeout: float = TIMEOUT) -> tuple[int, str, str]:
    """(status, html, final url) for one plain GET with the honest user agent. A network failure is status 0;
    it never raises."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(MAX_BYTES)
            charset = r.headers.get_content_charset() or "utf-8"
            return int(getattr(r, "status", 200) or 200), raw.decode(charset, errors="replace"), r.geturl()
    except urllib.error.HTTPError as exc:
        return int(exc.code or 0), "", url
    except Exception:  # noqa: BLE001  (a page that does not answer is a status, never a crash)
        return 0, "", url
