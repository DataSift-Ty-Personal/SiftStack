"""One YouTube video becomes a blog post on the business's own site, plus the pieces around it.

Portable: standard library plus `from . import ...` (the community skills carry this file).

A local home buyer films one video a week answering a seller's question. The same week the words of that video
become a post that answers the same question in writing: the answer in the first 40 to 100 words, question
headings, short paragraphs, the video embedded with its structured data, a real author, and internal links to the
seller avatar's pillar page and to sibling posts. Around the post come a Business Profile post, three social
captions, a newsletter paragraph, the Shorts, a new first line for the YouTube description and the links to add
from older pages (pack()).

The post is written from the transcript and nothing else. A model may draft it (a writer callable the caller
passes, which in SiftStack is inbound/drafts.draft_json); with no writer the post is assembled from the
transcript's own chapters, so it works with no model at all. Either way the facts are checked in code: every
number, year, dollar figure, law reference and place name in the post must appear in the transcript, the
business profile or the local facts given, and a pulled quote must be a sentence the video really says. A line
that fails is sent back to the model once, then dropped.

The published-assets record (assets(), mark_published()) is the contract the link builder reads: every post the
business has published, with its live URL, kind, topics and seller avatar. It lives in the inbound data dir,
never in the repo.

Nothing here publishes. The post is a file to paste into the site, or a WordPress draft a named person releases.
"""
from __future__ import annotations

import html as _html
import json
import os
import re
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import adsexport, avatars, compliance, content, cutplan, schema_ld, textrules, ytmeta

WORDS_MIN, WORDS_MAX = 900, 2200
INTRO_MIN, INTRO_MAX = 40, 100
TITLE_MAX, META_MAX = 60, 155
DENSITY_MAX = 0.02
MIN_LINKS = 3
PARA_MAX = 90                 # words in one paragraph before it stops reading as short
PARA_TARGET = 60
DRAFT_DAYS = 14               # a draft not marked published after this many days is named by the weekly watch
FEED_DAYS = 60                # videos this new without a post are named by the weekly watch
KINDS = ("guide", "video", "data", "page")
# The link builder's prospect kinds (inbound/links.py KINDS, highest value first). Kept here by name because
# this file travels without the link builder; link_angle() only ever names kinds a post can earn.
LINK_KINDS = ("data_story", "resource_page", "partner", "list_inclusion", "unlinked_mention", "podcast",
              "association", "community")
CTA_LABEL = content.CTA_LABEL
EMBED_HOST = "https://www.youtube-nocookie.com/embed/"
VIDEO_ID = re.compile(r"(?:youtube\.com/(?:watch\?[^\s<>|]*?v=|shorts/|live/|embed/)|youtu\.be/|"
                      r"youtube-nocookie\.com/embed/)([A-Za-z0-9_-]{11})")
# The topic bank's ids, mapped to the seller avatar whose cluster each belongs to (inbound/avatars.py).
BANK_AVATAR = {"probate": "inherited", "inherited": "inherited", "belongings": "inherited", "as_is": "repairs",
               "tenants": "landlord", "relocation": "moving", "divorce": "coowned", "foreclosure": "deadline",
               "liens": "deadline", "timeline": "general", "closing_costs": "general", "process": "general",
               "cash_offer": "general", "sell_vs_list": "general", "scams": "general"}
# How a public post names each avatar's house without naming a private situation (a Business Profile post, a
# newsletter and a social caption never say probate, foreclosure, divorce or a lien).
NEUTRAL = {"inherited": "selling a family house", "repairs": "selling a house that needs work",
           "landlord": "selling a rental house", "vacant": "selling an empty house",
           "moving": "selling a house before a move", "coowned": "selling a house owned with someone else",
           "deadline": "selling a house by a firm date", "general": "selling a house"}
STOP = {"a", "an", "the", "of", "in", "to", "and", "or", "for", "with", "about", "is", "are", "that", "so", "but",
        "on", "at", "your", "you", "we", "it", "this", "if", "be", "by", "as", "from", "my", "our", "how", "what",
        "when", "do", "does", "can", "i", "me", "near", "tn"}
QWORDS = ("what", "how", "who", "when", "where", "why", "which", "can", "do", "does", "is", "are", "should", "will",
          "would", "could", "did", "has", "have")
FILLER = re.compile(r"\b(um+|uh+|you know)\b[,]?\s*", re.I)
CTA_SPOKEN = re.compile(r"\b(call or text|give us a call|call us|text us|subscribe|hit the bell|like this video|"
                        r"link (is )?(in|below)|in the description|comment below|check out our|smash that)\b", re.I)
OPENERS = re.compile(r"^\s*(welcome|hi\b|hey\b|hello\b|in this (video|post|article)|today (we|i)|what'?s up)", re.I)
# A sentence that leans on the one before it ("Often it can", "That part", "Then it goes") reads wrong on its own:
# a takeaway, a pulled quote and a public post use only sentences that stand alone.
DANGLING = re.compile(r"^(it|its|it's|that|that's|this|those|these|then|so|and|but|or|often it|sometimes|once|yes|no|"
                      r"also|because|here|here's|there|which|they|he|she|i|i'm|i'd|we'll|thanks|let's|what i|"
                      r"some families)\b", re.I)
STRONG = re.compile(r"\b(only|never|always|must|should|ask|find|keep|bring|signs?|before|first|without|court|title)\b", re.I)
GUARANTEE = re.compile(r"\b(guarantee\w*|promise\w*)\b[^.?!]{0,40}\b(\d+\s*(days?|weeks?|hours?)|close|closing|"
                       r"timeline|price|offer|date|sale)\b|\b(close|closing|sold|sell|sale|offer|price)\b[^.?!]{0,30}"
                       r"\b(guaranteed|promised)\b", re.I)
TESTIMONIAL = re.compile(r"\b(testimonial|five[ -]?stars?|5[ -]?stars?|review(ed)? us|left (us )?a review|"
                         r"(a|our|one) (past |happy |recent )?(seller|client|customer|homeowner) (said|told us|wrote))\b",
                         re.I)
LAW = re.compile(r"(?i)\b(?:tenn(?:essee)?\.?\s+code(?:\s+ann(?:otated)?)?\.?|t\.?c\.?a\.?|section|statute|"
                 r"public chapter|chapter|rule|title)\s*(?:§+\s*)?\d[\w.\-]*|§+\s*\d[\w.\-]*")
ACT = re.compile(r"\b(?:[A-Z][a-z]+\s){1,5}(?:Act|Code|Statute)\b")
COUNTY = re.compile(r"\b((?:[A-Z][a-z]+\s){1,3})(County|Parish)\b")
CITY_OF = re.compile(r"\b(?:City|Town) of ([A-Z][a-z]+(?:\s[A-Z][a-z]+)?)\b")
STATES = ["Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware", "Florida",
          "Georgia", "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine",
          "Maryland", "Massachusetts", "Michigan", "Minnesota", "Mississippi", "Missouri", "Montana", "Nebraska",
          "Nevada", "New Hampshire", "New Jersey", "New Mexico", "New York", "North Carolina", "North Dakota", "Ohio",
          "Oklahoma", "Oregon", "Pennsylvania", "Rhode Island", "South Carolina", "South Dakota", "Tennessee", "Texas",
          "Utah", "Vermont", "Virginia", "Washington", "West Virginia", "Wisconsin", "Wyoming"]
STATE_RX = re.compile(r"\b(%s)\b" % "|".join(sorted((re.escape(s) for s in STATES), key=len, reverse=True)))
_UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
          "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
          "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_SCALE = {"hundred": 100, "thousand": 1000, "million": 1000000}
UNIT_WORDS = re.compile(r"^(days?|weeks?|months?|years?|hours?|percent|dollars?|houses?|homes?|times|steps?|ways?|"
                        r"hundred|thousand|million)$", re.I)
GENERIC_H2 = ["Where does it start?", "What happens next?", "What else should a seller know?",
              "What comes after that?", "What is worth asking about?", "What changes along the way?"]
WRITER_SYSTEM = (
    "You turn a local home buyer's YouTube video into a blog post on the business's own website. The post answers "
    "one question a homeowner searches for. Write only from the transcript and the local facts given: never add a "
    "number, a date, a dollar figure, a law, a court rule or a place that the transcript or the facts do not say. "
    "Plain words a homeowner uses, short paragraphs of two or three sentences, no hype. Never promise to stop or "
    "delay a foreclosure, never say a sale avoids probate, never guarantee a price or a timeline, never quote a "
    "review or a past seller. Return JSON with: seo_title (60 characters or fewer, names the place), "
    "meta_description (155 characters or fewer), h1, intro (40 to 100 words that answer the question in the first "
    "sentence), sections (a list of 3 to 8 objects with h2 written as a question, body as plain paragraphs "
    "separated by a blank line, and quotes: up to 2 sentences copied exactly from the transcript), faq (2 to 5 "
    "objects with q and a, only questions the transcript answers), takeaways (3 to 5 short sentences). Under each "
    "h2 the first two sentences answer its question completely, with no setup and no link; detail comes after. "
    "The owner's notes and the facts about the business, when given, are the business's own words and may be "
    "stated; never write a story about a past sale the owner did not tell.")
POST_READY_MAX = 1500          # the Business Profile post handed over on publish stays under this many characters


# ---------------------------------------------------------------------- small helpers
def _norm(text) -> str:
    return " ".join(str(text or "").split())


def _words(text) -> list[str]:
    return re.findall(r"[A-Za-z0-9']+", str(text or ""))


def word_count(text) -> int:
    return len(_words(text))


def _stem(w: str) -> str:
    w = w.lower().strip("'")
    for suf in ("ing", "ed"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[:-len(suf)]
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    return w


def _content_words(text) -> list[str]:
    return [_stem(w) for w in _words(str(text or "").lower()) if w.lower() not in STOP and len(w) > 1]


def _sentences(text) -> list[str]:
    t = _norm(text)
    return [s.strip() for s in re.split(r"(?<=[.?!])\s+", t) if s.strip()] if t else []


def _clip(text: str, limit: int) -> str:
    t = _norm(text)
    if len(t) <= limit:
        return t
    cut = t[:limit + 1].rsplit(" ", 1)[0].rstrip(" ,;:")
    return cut


def _first_sentences(text: str, limit: int) -> str:
    out = ""
    for s in _sentences(text):
        nxt = (out + " " + s).strip()
        if len(nxt) > limit:
            break
        out = nxt
    return out or _clip(text, limit)


def video_id_of(text: str) -> str:
    m = VIDEO_ID.search(str(text or ""))
    if m:
        return m.group(1)
    t = str(text or "").strip()
    return t if re.fullmatch(r"[A-Za-z0-9_-]{11}", t) else ""


def iso_duration(value) -> str:
    """ISO 8601 for a video's length: 'PT8M30S' from seconds, '8:30', '1:02:03' or an ISO value already."""
    if value in (None, ""):
        return ""
    t = str(value).strip()
    if t.upper().startswith("PT"):
        return t.upper()
    if re.fullmatch(r"\d+(\.\d+)?", t):
        secs = int(round(float(t)))
    elif re.fullmatch(r"\d{1,2}(:\d{2}){1,2}", t):
        parts = [int(x) for x in t.split(":")]
        secs = parts[-1] + parts[-2] * 60 + (parts[-3] * 3600 if len(parts) == 3 else 0)
    else:
        return ""
    if secs <= 0:
        return ""
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    return "PT" + ("%dH" % h if h else "") + ("%dM" % m if m else "") + ("%dS" % s if s or not (h or m) else "")


def slug_of(text: str) -> str:
    kept = [w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if w not in STOP or w == "in"]
    out = "-".join(kept).strip("-")
    while len(out) > 60 and "-" in out:
        out = out.rsplit("-", 1)[0]
    return out[:60] or "post"


# ---------------------------------------------------------------------- the facts check
def _spoken_numbers(text: str) -> set[str]:
    """Numbers said in words ('seven days', 'fifteen hundred', 'twenty five'), as digit strings."""
    out: set[str] = set()
    toks = re.findall(r"[a-z]+", str(text or "").lower())
    i = 0
    while i < len(toks):
        if toks[i] not in _UNITS and toks[i] not in _TENS and not (toks[i] == "a" and i + 1 < len(toks)
                                                                 and toks[i + 1] in _SCALE):
            i += 1
            continue
        total, cur, j, seen = 0, 0, i, False
        while j < len(toks):
            w = toks[j]
            if w in _UNITS:
                cur += _UNITS[w]
                seen = True
            elif w in _TENS:
                cur += _TENS[w]
                seen = True
            elif w == "a" and j + 1 < len(toks) and toks[j + 1] in _SCALE and not seen:
                cur = 1
                seen = True
            elif w in _SCALE and seen:
                if w == "hundred":
                    cur = max(cur, 1) * 100
                else:
                    total += max(cur, 1) * _SCALE[w]
                    cur = 0
            elif w == "and" and seen and j + 1 < len(toks) and (toks[j + 1] in _UNITS or toks[j + 1] in _TENS):
                pass
            else:
                break
            out.add(str(total + cur))
            j += 1
        i = max(j, i + 1)
    return out


class Ground:
    """What the post may state: the transcript, the profile and the local facts given, read once."""

    def __init__(self, text: str):
        self.text = _norm(text)
        self.low = self.text.lower()
        self.nums = {n.replace(",", "").rstrip(".") for n in content.NUM_RX.findall(self.text)}
        self.nums |= _spoken_numbers(self.text)

    def has_place(self, name: str) -> bool:
        n = _norm(name).lower()
        if not n:
            return True
        if n in self.low:
            return True
        bare = re.sub(r"\s+(county|parish)$", "", n).strip()
        return bool(bare) and re.search(r"\b%s\b" % re.escape(bare), self.low) is not None and n.endswith(("county", "parish"))

    def missing(self, line: str) -> list[str]:
        """What one line states that nothing given says: numbers, years, dollar figures, law references, places."""
        t = str(line or "")
        out: list[str] = []
        for n in content.NUM_RX.findall(t):
            k = n.replace(",", "").rstrip(".")
            if k and k not in self.nums and n not in out:
                out.append(n)
        toks = re.findall(r"[A-Za-z]+", t.lower())
        for i, w in enumerate(toks):
            if (w in _UNITS or w in _TENS) and i + 1 < len(toks) and UNIT_WORDS.match(toks[i + 1]):
                val = _spoken_numbers(" ".join(toks[i:i + 4]))
                big = {v for v in val if int(v) >= 3}
                if big and not (big & self.nums):
                    out.append("%s %s" % (w, toks[i + 1]))
        for m in LAW.finditer(t):
            ref = _norm(m.group(0)).lower()
            digits = re.sub(r"[^\d]", "", ref)
            if digits and digits not in re.sub(r"[^\d ]", "", self.low).replace(" ", ""):
                out.append(m.group(0).strip())
        for m in ACT.finditer(t):
            if m.group(0).lower() not in self.low:
                out.append(m.group(0))
        for m in COUNTY.finditer(t):
            name = _norm(m.group(1) + m.group(2))
            name = re.sub(r"^(The|In|Of|And|For|At|From)\s+", "", name)
            # The pattern takes up to three capitalized words before "County", so a sentence's first word rides
            # along ("Whether Knox County"): the name is known when any of its tails is (live 2026-12-08: a real
            # first draft went back to the model for that alone).
            words = name.split()
            if not any(self.has_place(" ".join(words[i:])) for i in range(max(1, len(words) - 1))):
                out.append(name)
        for m in CITY_OF.finditer(t):
            if m.group(1).lower() not in self.low:
                out.append(m.group(0))
        for m in STATE_RX.finditer(t):
            if m.group(1).lower() not in self.low:
                out.append(m.group(1))
        seen: list[str] = []
        for x in out:
            if x not in seen:
                seen.append(x)
        return seen


def profile_ground(profile: dict) -> str:
    """The profile's own words a post may repeat: the business, its people, its places and its facts."""
    p = profile or {}
    b = p.get("business") or {}
    area = p.get("service_area") or {}
    voice = p.get("voice") or {}
    pl = content.places_of(p)
    bits = [b.get("name"), b.get("site"), b.get("phone"), b.get("description"), b.get("owner_first_name"),
            b.get("owner_name"), b.get("owner_role"), b.get("owner_bio"), b.get("founded"), voice.get("sender_first_name"),
            voice.get("brand_line"), pl.get("state"), pl.get("state_name"), pl.get("base_city")]
    bits += pl.get("counties") or []
    bits += pl.get("cities") or []
    bits += pl.get("neighborhoods") or []
    bits += [str(c) for c in area.get("counties") or []]
    for k, v in (p.get("facts") or {}).items():
        if v not in (None, ""):
            bits.append("%s %s" % (str(k).replace("_", " "), v))
    return " . ".join(str(x) for x in bits if x not in (None, ""))


def transcript_sentences(cues: list, plain: str) -> list[str]:
    if cues:
        return [_norm(s.text) for s in cutplan.sentences(cues) if _norm(s.text)]
    return _sentences(plain)


def is_quote(quote: str, sentences: list[str]) -> bool:
    """True when the quote is one sentence of the transcript, or a run of two or three in a row (whitespace
    normalized, nothing else forgiven)."""
    q = _norm(quote)
    if not q:
        return False
    for i in range(len(sentences)):
        for k in (1, 2, 3):
            if i + k <= len(sentences) and _norm(" ".join(sentences[i:i + k])) == q:
                return True
    return False


# ---------------------------------------------------------------------- the line rules
def _line_blocks(text: str, facts: dict | None = None) -> list[str]:
    """What blocks one line of a post: the page copy rules (inbound/compliance.py, landing_page channel), a
    sale that avoids probate, a guaranteed price or timeline, a dash or a machine-written word."""
    t = str(text or "")
    out = ["BLOCK %s: %s" % (f.rule, f.message) for f in content.page_findings(t, facts=facts)
           if f.severity == compliance.BLOCK]
    if avatars.AVOID_PROBATE.search(t):
        out.append("BLOCK AVOID-PROBATE: says a sale avoids or skips probate")
    m = GUARANTEE.search(t)
    if m:
        out.append("BLOCK GUARANTEE: a guaranteed price or timeline ('%s')" % m.group(0)[:60])
    return out


def _ok_line(text: str, facts: dict | None = None) -> bool:
    t = str(text or "")
    if not t.strip() or textrules.common_problems(t) or _line_blocks(t, facts):
        return False
    if textrules.PHONE.search(t) or textrules.URL.search(t) or textrules.EMAIL.search(t) or CTA_SPOKEN.search(t):
        return False
    return not TESTIMONIAL.search(t)


def clean_sentence(text: str) -> str:
    s = _norm(text)
    s = content.LEAD_FILLER.sub("", s).strip()
    s = FILLER.sub("", s).strip()
    s = textrules.strip_dashes(s)
    s = re.sub(r"\s+([,.?!])", r"\1", s)
    s = re.sub(r"^[,;:\s]+", "", s)
    return textrules.sentence_case(s)


def _paragraphs(sents: list[str]) -> list[str]:
    out, cur = [], []
    for s in sents:
        if cur and (len(cur) >= 3 or word_count(" ".join(cur + [s])) > PARA_TARGET):
            out.append(" ".join(cur))
            cur = []
        cur.append(s)
    if cur:
        out.append(" ".join(cur))
    return out


def has_keyword(text: str, keyword: str) -> bool:
    """The keyword is present when the phrase is, or when every content word of it is (a stem match: sell and
    selling, house and houses)."""
    t, k = _norm(text).lower(), _norm(keyword).lower()
    if not k:
        return True
    if k in t:
        return True
    need = set(_content_words(k))
    have = set(_content_words(t))
    return bool(need) and need <= have


def density(text: str, keyword: str) -> float:
    k = _norm(keyword).lower()
    n = word_count(text)
    if not k or not n:
        return 0.0
    hits = len(re.findall(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(k), _norm(text).lower()))
    return hits * max(1, word_count(k)) / float(n)


# ---------------------------------------------------------------------- where links point
def site_of(profile: dict) -> str:
    return str(((profile or {}).get("business") or {}).get("site") or "").strip().rstrip("/")


def blog_base(profile: dict) -> str:
    blog = (profile or {}).get("blog") or {}
    base = str(blog.get("base_url") or "").strip()
    if base:
        return base.rstrip("/") + "/"
    site = site_of(profile)
    return (site + "/blog/") if site else ""


def post_url(profile: dict, slug: str) -> str:
    base = blog_base(profile)
    return (base + slug + "/") if base else ""


def landing_url(profile: dict, avatar: str) -> str:
    """The avatar's landing page: the site (or blog.landing_url) with ?a=<avatar>, the variant the ads use."""
    blog = (profile or {}).get("blog") or {}
    url = str(blog.get("landing_url") or "").strip() or site_of(profile)
    if not url:
        return ""
    if not url.endswith("/") and "?" not in url and url.count("/") <= 2:
        url += "/"
    param = avatars.url_param(avatar)
    return adsexport.with_param(url, param) if param else url


def pillar_url(profile: dict, avatar: str) -> tuple[str, bool]:
    """(the avatar's pillar page, whether it is its own page). content.pillars names the page the owner built;
    until then the avatar's landing variant stands in for it."""
    pillars = ((profile or {}).get("content") or {}).get("pillars") or {}
    own = str(pillars.get(avatar) or pillars.get(avatars.GENERAL if avatar == avatars.GENERAL else avatar) or "").strip()
    if own:
        return own, True
    return landing_url(profile, avatar), False


def cta_url(profile: dict, avatar: str, slug: str) -> str:
    url = landing_url(profile, avatar)
    return ytmeta.utm(url, source="blog", medium="organic", campaign=slug) if url else ""


def embed_html(video_id: str, title: str) -> str:
    if not video_id:
        return ""
    return ('<iframe width="560" height="315" src="%s%s" title="%s" frameborder="0" loading="lazy" '
            'allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" '
            'referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>'
            % (EMBED_HOST, video_id, _html.escape(title or "Video", quote=True)))


# ---------------------------------------------------------------------- what the post is about
def avatar_for(avatar: str, text: str, bank: dict | None) -> str:
    a = str(avatar or "").strip().lower()
    if a in avatars.ORDER or a == avatars.GENERAL:
        return a
    if avatars.says_inherited(text):
        return "inherited"
    got = avatars.avatar_of_words(text) or ""
    if got in avatars.ORDER:
        return got
    if bank and BANK_AVATAR.get(bank["id"]):
        return BANK_AVATAR[bank["id"]]
    return avatars.GENERAL


def default_keyword(avatar: str, subject: str, place: str, hint: str = "") -> str:
    """The search the post targets when the ask names none: the avatar's phrase seed closest to what the video is
    about, with the place, else the topic with the place."""
    if avatar in avatars.ORDER:
        seeds = list(avatars.get(avatar)["google"].get("phrase") or [])
        if seeds:
            about = set(_content_words("%s %s" % (subject, hint)))
            best = max(seeds, key=lambda x: (len(set(_content_words(x)) & about), -seeds.index(x)))
            return ("%s %s" % (best, place.lower())).strip()
    return ("%s in %s" % (subject.lower(), place.lower())).strip()


def topics_of(art: dict, bank: dict | None, plain: str) -> list[str]:
    """Lowercase words and phrases the post is about (the link builder matches prospects on them)."""
    out: list[str] = []

    def add(x):
        x = _norm(x).lower().strip(" .,:;?!")
        if x and x not in out:
            out.append(x)
    add(art.get("keyword"))
    add(re.sub(r"\s+in\s+.*$", "", str(art.get("subject") or "")))
    if bank:
        add(bank["id"].replace("_", " "))
        low = plain.lower()
        for kw in bank.get("keywords") or []:
            if kw.lower() in low:
                add(kw)
    if art.get("avatar") in avatars.ORDER:
        add(avatars.name_of(art["avatar"]))
    add(art.get("place"))
    return out[:12]


# ---------------------------------------------------------------------- the template post
def parse_chapters(text: str) -> list[tuple[float, str]]:
    """The video's own chapters as pasted from its YouTube description ("0:00 Intro | 1:35 Who signs"), one per
    line or split by |: [(seconds, label)], in order. A part without a time is skipped."""
    out = []
    for part in re.split(r"\s*\|\s*|\n", str(text or "")):
        m = re.match(r"\s*(\d{1,2}(?::\d{2}){1,2})\s+(.+?)\s*$", part)
        if not m:
            continue
        bits = [int(x) for x in m.group(1).split(":")]
        secs = bits[-1] + bits[-2] * 60 + (bits[-3] * 3600 if len(bits) == 3 else 0)
        out.append((float(secs), m.group(2)))
    return sorted(out)


def _chapters_norm(chapters) -> list[tuple[float, str]]:
    out = []
    for c in chapters or []:
        if isinstance(c, dict):
            t, n = c.get("start", c.get("t", 0)), c.get("title") or c.get("name") or c.get("label") or ""
        else:
            t, n = (list(c) + [0, ""])[:2]
        try:
            out.append((float(t), _norm(n)))
        except (TypeError, ValueError):
            continue
    return sorted(out)


def _groups(cues: list, plain: str, chapters: list[tuple[float, str]]) -> list[dict]:
    """The talk in parts: [{"name", "sentences": [raw sentence]}], by the chapters when there are times, else
    even splits of the sentences."""
    if cues:
        sents = cutplan.sentences(cues)
        chs = chapters or content.chapters_from_cues(cues)
        if chs:
            out = []
            for i, (t, name) in enumerate(chs):
                end = chs[i + 1][0] if i + 1 < len(chs) else float("inf")
                part = [_norm(s.text) for s in sents if t - 0.01 <= s.start < end and _norm(s.text)]
                if part:
                    out.append({"name": name, "sentences": part})
            if len(out) >= 2:
                return out
        raw = [_norm(s.text) for s in sents if _norm(s.text)]
    else:
        raw = _sentences(plain)
    k = max(3, min(8, int(round(word_count(" ".join(raw)) / 220.0)))) if raw else 0
    if not raw:
        return []
    size = max(1, -(-len(raw) // k))
    return [{"name": "", "sentences": raw[i:i + size]} for i in range(0, len(raw), size)]


def _spoken_question(sents: list[str]) -> str:
    for s in sents:
        c = clean_sentence(s)
        if not c.endswith("?"):
            continue
        n = word_count(c)
        first = (_words(c.lower()) or [""])[0]
        if 4 <= n <= 18 and first in QWORDS and _ok_line(c):
            return c
    return ""


def _bank_questions(bank: dict | None, place: str) -> list[tuple[str, str]]:
    """(question, the words it is about) from the topic bank: its objections, and its steps as questions."""
    if not bank:
        return []
    v = {"place": place, "county": place, "state": "", "state_name": "", "business": "", "owner": "", "brand": "",
         "phone": "", "site": ""}
    out = []
    for q, a in bank.get("objections") or []:
        out.append((content._fill(q, v), "%s %s" % (q, a)))
    # The steps as the questions a seller asks (content.STEP_Q), with the step's own words to match against.
    asked = content.page_questions(bank, v) if bank.get("steps") else []
    for (head, lines), (q, a) in zip(bank.get("steps") or [], asked):
        out.append((q, "%s %s %s" % (head, " ".join(lines), a)))
    return out


def owner_notes(notes) -> tuple[list[str], str]:
    """(facts, story) from the owner's notes given with a video: each line is a fact in the owner's own words (a
    'Fact:' prefix is dropped); a line that starts 'Story:' is the owner's own closing story. The owner's words are
    the business's own facts, so a post may state them."""
    lines = notes if isinstance(notes, (list, tuple)) else str(notes or "").splitlines()
    facts, story = [], []
    for raw in lines:
        t = _norm(raw)
        if not t:
            continue
        m = re.match(r"(?i)^(fact|story|note)s?\s*:\s*", t)
        kind = m.group(1).lower() if m else "fact"
        t = t[m.end():].strip() if m else t
        if t:
            (story if kind == "story" else facts).append(t)
    return facts, " ".join(story)


def _overlap(a: str, b: str) -> int:
    return len(set(_content_words(a)) & set(_content_words(b)))


def _template(cues, plain, profile, *, keyword, place, subject, h1, bank, chapters, facts, lead_name) -> dict:
    groups = _groups(cues, plain, chapters)
    bankq = _bank_questions(bank, place)
    used_q: set[str] = set()
    sections = []
    for i, g in enumerate(groups):
        raw = g["sentences"]
        body = [clean_sentence(s) for s in raw]
        body = [s for s in body if word_count(s) >= 4 and _ok_line(s, facts)]
        if not body:
            continue
        text = " ".join(body)
        q = _spoken_question(raw)
        if not q or q.lower() in used_q:
            best, score = "", 1
            for cand, about in bankq:
                if cand.lower() in used_q:
                    continue
                sc = _overlap(text, about)
                if sc > score:
                    best, score = cand, sc
            q = best
        if not q or q.lower() in used_q:
            pool = [x for x in GENERIC_H2 if x.lower() not in used_q]
            pool = [x for x in pool if i == 0 or x != GENERIC_H2[0]] or pool
            q = pool[0] if pool else "What else matters?"
        used_q.add(q.lower())
        quote, qscore = "", -1
        kq = set(_content_words(keyword)) | set(_content_words(" ".join((bank or {}).get("keywords") or [])))
        for s in raw:
            n = word_count(s)
            if 8 <= n <= 28 and not content.LEAD_FILLER.match(s) and not FILLER.search(s) and _ok_line(s, facts) \
                    and s[:1].isupper() and s.rstrip()[-1:] in ".!" and not DANGLING.match(s):
                sc = len(set(_content_words(s)) & kq) * 2 + len(STRONG.findall(s))
                if sc > qscore:
                    quote, qscore = s, sc
        body = [s for s in body if s != quote] or body
        sections.append({"h2": q, "body": "\n\n".join(_paragraphs(body)), "quotes": [quote] if quote else []})
    allsents = [clean_sentence(s) for g in groups for s in g["sentences"]]
    allsents = [s for s in allsents if word_count(s) >= 5 and _ok_line(s, facts) and not s.endswith("?")]
    kwords = set(_content_words(keyword)) | set(_content_words(" ".join((bank or {}).get("keywords") or [])))
    first_part = allsents[:max(6, len(allsents) // 3)]
    ranked = sorted(first_part, key=lambda s: -len(set(_content_words(s)) & kwords))
    picked = [s for s in first_part if s in ranked[:4]]
    about = (h1 or subject or "selling a house").rstrip(".?!")
    about = about[:1].lower() + about[1:]
    if place and place.lower() not in about.lower():
        about = "%s in %s" % (about, place)
    lead = "Here is the short answer on %s, from our video%s." % (about, (" with %s" % lead_name) if lead_name else "")
    intro = lead
    for s in picked:
        nxt = intro + " " + s
        if word_count(nxt) > INTRO_MAX:
            break
        intro = nxt
    for s in allsents:
        if word_count(intro) >= INTRO_MIN:
            break
        if s in intro:
            continue
        nxt = intro + " " + s
        if word_count(nxt) > INTRO_MAX:
            break
        intro = nxt
    take = []
    for sec in sections:
        best = ""
        for s in _sentences(sec["body"]):
            if 8 <= word_count(s) <= 25 and not s.endswith("?") and s not in take and not DANGLING.match(s):
                if not best or len(set(_content_words(s)) & kwords) > len(set(_content_words(best)) & kwords):
                    best = s
        if best:
            take.append(best)
    return {"intro": intro, "sections": sections, "takeaways": take[:5]}


def _faq(cues, plain, sentences_raw: list[str], bank, place, paa, facts, skip: set[str]) -> list[dict]:
    """Questions the transcript answers: questions said in the video with the sentences after them, and the topic
    bank's or People Also Ask questions only where a stretch of the transcript answers them."""
    out: list[dict] = []
    seen = set(x.lower() for x in skip)
    clean = [clean_sentence(s) for s in sentences_raw]
    for i, s in enumerate(clean):
        if not s.endswith("?") or len(out) >= 4:
            continue
        first = (_words(s.lower()) or [""])[0]
        if first not in QWORDS or not 4 <= word_count(s) <= 18 or s.lower() in seen or not _ok_line(s, facts):
            continue
        ans = [x for x in clean[i + 1:i + 3] if not x.endswith("?") and _ok_line(x, facts)]
        if ans and word_count(" ".join(ans)) >= 10:
            out.append({"q": s, "a": " ".join(ans), "source": "said in the video"})
            seen.add(s.lower())
    objections = (bank or {}).get("objections") or []
    cands = [(q, about, "topic bank") for q, about in _bank_questions(bank, place)[:len(objections)]]
    cands += [(textrules.sentence_case(_norm(q).rstrip("?")) + "?", q, "people also ask") for q in paa or [] if _norm(q)]
    asked = [set(_content_words(x)) for x in seen]
    for q, about, src in cands:
        if len(out) >= 5 or q.lower() in seen or not _ok_line(q, facts):
            continue
        qw = set(_content_words(q))
        if qw and any(len(qw & a) >= max(2, int(0.6 * len(qw))) for a in asked):
            continue
        best, score = None, 0
        for i in range(len(clean) - 1):
            window = [x for x in clean[i:i + 2] if not x.endswith("?")]
            if not window:
                continue
            sc = _overlap(" ".join(window), about)
            if sc > score:
                best, score = window, sc
        need = max(3, int(len(set(_content_words(q))) * 0.6))
        if best and score >= need and all(_ok_line(x, facts) for x in best):
            out.append({"q": q, "a": " ".join(best), "source": src})
            seen.add(q.lower())
            asked.append(qw)
    return out


# ---------------------------------------------------------------------- the article
def _seo_title(h1: str, subject: str, place: str, keyword: str) -> str:
    cands = [h1, "%s in %s" % (subject, place), "%s: %s" % (place, subject)]
    for c in cands:
        c = textrules.sentence_case(_norm(c))
        if c and len(c) <= TITLE_MAX and place.lower() in c.lower():
            return c
    room = TITLE_MAX - len(" in %s" % place)
    short = _clip(subject, max(10, room))
    return textrules.sentence_case("%s in %s" % (short, place))[:TITLE_MAX]


def _meta(intro: str, h1: str) -> str:
    """The meta description: the H1 and the first answer sentence when both fit, else the answer alone."""
    body = re.sub(r"^Here is the short answer on [^.]*\.\s*", "", intro) or intro
    first = (_sentences(body) or [""])[0]
    both = "%s. %s" % (h1.rstrip(".?!"), first)
    if first and len(both) <= META_MAX:
        return both
    if first and len(first) <= META_MAX:
        return first
    return _first_sentences(body, META_MAX)[:META_MAX]


def _internal_links(profile, avatar, slug, place, topics, have) -> list[dict]:
    out: list[dict] = []
    purl, own = pillar_url(profile, avatar)
    if purl:
        anchor = avatars.landing(avatar, profile, area=place)["headline"].split(",")[0] if avatar in avatars.ORDER \
            else "how we buy houses in %s" % place
        out.append({"anchor": anchor[:1].lower() + anchor[1:], "url": purl, "kind": "pillar",
                    "why": "the %s pillar page%s" % (avatars.name_of(avatar).lower(),
                                                    "" if own else " (the landing variant stands in until it exists)")})
    tset = set(t for t in topics)
    sibs = []
    for r in have or []:
        if r.get("slug") == slug or not str(r.get("url") or "").startswith("http"):
            continue
        shared = tset & set(r.get("topics") or [])
        same = r.get("avatar") == avatar
        if same or shared:
            sibs.append(((2 if same else 0) + len(shared), r))
    for _, r in sorted(sibs, key=lambda x: -x[0])[:2]:
        t = _norm(r.get("title") or r.get("url"))
        out.append({"anchor": t[:1].lower() + t[1:], "url": r["url"], "kind": "sibling",
                    "why": "a post in the same cluster" if r.get("avatar") == avatar else "a post on a shared topic"})
    for pg in ((profile or {}).get("content") or {}).get("pages") or []:
        if len(out) >= 4:
            break
        url = str((pg or {}).get("url") or "")
        if url and url not in {x["url"] for x in out}:
            t = _norm(pg.get("title") or url)
            out.append({"anchor": t[:1].lower() + t[1:], "url": url, "kind": "page", "why": "a page the site already has"})
    site = site_of(profile)
    if site and len(out) < MIN_LINKS and site + "/" not in {x["url"] for x in out}:
        name = _norm(((profile or {}).get("business") or {}).get("name") or "our home page")
        out.append({"anchor": name, "url": site + "/", "kind": "home", "why": "the home page"})
    return out


def _author(profile: dict) -> dict:
    b = (profile or {}).get("business") or {}
    voice = (profile or {}).get("voice") or {}
    full = _norm(b.get("owner_name"))
    first = _norm(b.get("owner_first_name") or voice.get("sender_first_name"))
    name = full or first
    biz = _norm(b.get("name"))
    pl = content.places_of(profile or {})
    areas = pl["counties"][:2] or pl["cities"][:2]
    where = " and ".join(areas) if areas else ""
    bio = _norm(b.get("owner_bio"))
    role = _norm(b.get("owner_role"))
    if not bio and name:
        brand = _norm(voice.get("brand_line") or "a local home buyer")
        bio = "%s %s%s, %s%s." % (name, ("is the %s of" % role) if role else "runs", (" " + biz) if biz else " the business",
                                 brand, (" in %s" % where) if where else "")
        bio = re.sub(r"\s+", " ", bio)
    return {"name": name, "full_name": bool(full), "role": role or ("owner of %s" % biz if biz else ""), "bio": bio,
            "url": _norm(b.get("owner_url"))}


def _node_clean(v):
    if isinstance(v, dict):
        return {k: _node_clean(x) for k, x in v.items() if x not in (None, "", [], {})}
    if isinstance(v, list):
        return [_node_clean(x) for x in v if x not in (None, "", [], {})]
    return v


def schema_nodes(art: dict, profile: dict, *, content_url: str = "", today: date | None = None) -> list[dict]:
    site = site_of(profile)
    b = (profile or {}).get("business") or {}
    url = art.get("url") or ""
    vid = art.get("video_id") or ""
    thumb = "https://i.ytimg.com/vi/%s/hqdefault.jpg" % vid if vid else ""
    biz_id = (site + "/#business") if site else ""
    nodes = []
    blog = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": art.get("h1", "")[:110],
            "description": art.get("meta_description"), "url": url, "mainEntityOfPage": url,
            "datePublished": (today or date.today()).isoformat(), "keywords": art.get("keyword"),
            "author": {"@type": "Person", "name": (art.get("author") or {}).get("name"),
                       "url": (art.get("author") or {}).get("url")},
            "publisher": {"@type": "Organization", "@id": biz_id, "name": b.get("name"), "url": site or None},
            "image": thumb, "video": {"@id": (url + "#video") if url else None}}
    nodes.append(_node_clean(blog))
    if vid:
        video = {"@context": "https://schema.org", "@type": "VideoObject", "@id": (url + "#video") if url else None,
                 "name": art.get("video_title") or art.get("h1"),
                 "description": art.get("meta_description") or _first_sentences(art.get("intro", ""), 300),
                 "thumbnailUrl": [thumb], "uploadDate": art.get("video_published") or None,
                 "duration": art.get("duration") or None, "embedUrl": "https://www.youtube.com/embed/%s" % vid,
                 "contentUrl": content_url or None}
        nodes.append(_node_clean(video))
    pairs = [(f["q"], f["a"]) for f in art.get("faq") or [] if f.get("q") and f.get("a")]
    if pairs:
        nodes.append(schema_ld.faq(pairs))
    crumbs = [(n, u) for n, u in (("Home", (site + "/") if site else ""), ("Blog", blog_base(profile)),
                                   (art.get("h1", ""), url)) if u]
    if len(crumbs) >= 2:
        nodes.append(schema_ld.breadcrumbs(crumbs))
    return nodes


def _table_after(art: dict) -> int:
    """The section the table follows (its bank step's place, else the last section); -1 with no table."""
    tb, secs = art.get("table"), art.get("sections") or []
    if not tb or not secs:
        return -1
    return min(int(tb.get("after") or 0), len(secs) - 1)


def story_line(art: dict) -> str:
    """The owner's closing story, or the visible placeholder while there is none ('' for a post made before)."""
    st = art.get("story")
    if st is None:
        return ""
    return (st or {}).get("text") or content.STORY_SLOT


def suggest_site_links(target_url: str, keyword: str, topics, pages) -> tuple[list[dict], str]:
    """Links to the post from the site's existing pages (inbound/linkgraph.suggest_links_to, read lazily): up to 5
    {source, anchor, sentence, score}, each anchor copied word for word from a real sentence. With no site pages,
    or without linkgraph here: ([], "link map"), and the pack's links from the business's own posts stand."""
    if not pages or not target_url:
        return [], "link map"
    try:
        from . import linkgraph
    except ImportError:
        return [], "link map"
    phrases = [p for p in [keyword] + [t for t in topics or [] if t != keyword][:3] if p]
    try:
        got = linkgraph.suggest_links_to(target_url, phrases, list(pages), max_links=5)
    except Exception:  # noqa: BLE001  (a page the reader cannot parse never stops a post)
        return [], "link map"
    return [{"source": x.get("source"), "anchor": x.get("anchor"), "sentence": x.get("sentence"),
             "score": x.get("score")} for x in got or [] if x.get("source") and x.get("anchor")], "linkgraph"


def page_text(art: dict) -> str:
    """Every word a reader sees, in reading order (the checks run on this)."""
    parts = [art.get("h1", ""), art.get("intro", "")]
    after = _table_after(art)
    for i, s in enumerate(art.get("sections") or []):
        parts += [s.get("h2", ""), s.get("body", "")] + list(s.get("quotes") or [])
        if i == after:
            parts += content.table_lines(art.get("table"))
    if story_line(art):
        parts.append(story_line(art))
    for f in art.get("faq") or []:
        parts += [f.get("q", ""), f.get("a", "")]
    parts += list(art.get("takeaways") or [])
    parts.append((art.get("cta") or {}).get("text", ""))
    parts.append((art.get("author") or {}).get("bio", ""))
    return "\n\n".join(p for p in parts if p)


def _lines_of(art: dict) -> list[str]:
    """Every sentence the post states in its own words (quotes are checked against the transcript instead)."""
    out = [art.get("seo_title", ""), art.get("meta_description", ""), art.get("h1", "")]
    out += _sentences(art.get("intro", ""))
    for s in art.get("sections") or []:
        out.append(s.get("h2", ""))
        out += _sentences(s.get("body", ""))
    for f in art.get("faq") or []:
        out += [f.get("q", "")] + _sentences(f.get("a", ""))
    out += list(art.get("takeaways") or [])
    out += _sentences((art.get("cta") or {}).get("text", ""))
    return [x for x in out if x]


def _from_writer(data, ground: Ground, sents: list[str], facts: dict | None) -> tuple[dict, list[str]]:
    """The model's JSON held to the rules: (the parts that pass, what failed). A line that states something
    nothing given says, breaks a copy rule, or a quote the video never said, is named and left out."""
    bad: list[str] = []
    if not isinstance(data, dict):
        return {}, ["the draft was not a JSON object"]

    def keep_text(text, what) -> str:
        kept = []
        for s in _sentences(textrules.strip_dashes(str(text or ""))):
            miss = ground.missing(s)
            why = (["states %s, which the transcript and the facts never say" % ", ".join(miss[:3])] if miss else []) + \
                [x for x in _line_blocks(s, facts)] + textrules.common_problems(s)
            if TESTIMONIAL.search(s):
                why.append("quotes a review or a past seller")
            if why:
                bad.append("%s: '%s' (%s)" % (what, _clip(s, 120), "; ".join(why)[:200]))
            else:
                kept.append(s)
        return " ".join(kept)

    out: dict = {}
    for k in ("seo_title", "meta_description", "h1", "intro"):
        if data.get(k):
            out[k] = keep_text(data[k], k)
    secs = []
    for i, s in enumerate(data.get("sections") or []):
        if not isinstance(s, dict):
            continue
        h2 = keep_text(s.get("h2"), "section %d heading" % (i + 1))
        paras = [keep_text(p, "section %d" % (i + 1)) for p in re.split(r"\n\s*\n", str(s.get("body") or ""))]
        paras = [p for p in paras if p]
        quotes = []
        for q in s.get("quotes") or []:
            if is_quote(q, sents):
                quotes.append(_norm(q))
            else:
                bad.append("section %d quote: '%s' is not a sentence the video says" % (i + 1, _clip(str(q), 100)))
        if h2 and paras:
            secs.append({"h2": h2, "body": "\n\n".join(paras), "quotes": quotes[:2]})
    if secs:
        out["sections"] = secs
    faq = []
    for f in data.get("faq") or []:
        if isinstance(f, dict):
            q, a = keep_text(f.get("q"), "FAQ question"), keep_text(f.get("a"), "FAQ answer")
            if q and a:
                faq.append({"q": q, "a": a, "source": "drafted from the transcript"})
    if faq:
        out["faq"] = faq
    take = [keep_text(t, "takeaway") for t in data.get("takeaways") or []]
    take = [t for t in take if t]
    if take:
        out["takeaways"] = take[:5]
    return out, bad


def article(transcript, profile: dict, *, title: str = "", video_url: str = "", video_id: str = "", keyword: str = "",
            avatar: str = "", chapters=None, published: str = "", duration: str = "", local_facts=None, writer=None,
            paa=None, other_posts: dict | None = None, testimonials=None, have=None, content_url: str = "",
            today: date | None = None, slug: str = "", notes=None, brief_facts=None, brief_story: str = "",
            site_pages: list[dict] | None = None) -> dict:
    """The blog post for one video. transcript is caption text (VTT, SRT, SBV, the transcript panel) or plain text,
    or a list of cues. writer(system, user) -> (parsed JSON or None, usd) drafts it when given; without one the
    post is assembled from the transcript's chapters. have is the business's earlier posts (records()), for the
    internal links; other_posts maps a URL to a post's text, for the doorway check. slug overrides the one made
    from the keyword (free_slug gives one when another video's post already holds it).

    notes are the owner's own notes with the video (owner_notes: facts, and a 'Story:' line), brief_facts the
    business brief's statements (inbound/brief.facts()) and brief_story its owner-given closing story: all three
    count as the business's own facts in the grounding, so a draft may state them. A post with no story from the
    owner shows content.STORY_SLOT, never an invented one. site_pages (crawled pages of the business's site) let
    inbound/linkgraph suggest links to the post from pages that already exist, when that module is installed."""
    profile = profile or {}
    if isinstance(transcript, list):
        cues, plain = transcript, content.transcript_text(transcript)
    else:
        cues, plain = content.parse_captions(transcript or "")
    facts_given = [_norm(x) for x in local_facts or [] if _norm(x)]
    owner_facts, owner_story = owner_notes(notes)
    bfacts = [_norm(x) for x in brief_facts or [] if _norm(x)]
    pfacts = content.facts_of(profile)
    ground = Ground(" . ".join([plain, profile_ground(profile)] + facts_given + owner_facts + bfacts +
                               [owner_story or _norm(brief_story)]))
    sents = transcript_sentences(cues, plain)
    pl = content.places_of(profile)
    raw_topic, place = content.split_place(keyword or title, profile) if (keyword or title) else ("", "")
    if not place:
        counts = content.place_counts(plain, profile)
        place = counts[0][0] if counts else ""
    bank = content.match_topic(keyword) if keyword else None
    bank = bank or (content.match_topic(title) if title else None) or content.match_topic(plain[:20000], strong_only=True)
    if not place:
        place = content.default_place(pl, (bank or {}).get("scope") or "city") or pl.get("state_name") or "your area"
    subject = (bank or {}).get("subject") or (_norm(raw_topic).rstrip("?.") or "Selling a house")
    aid = avatar_for(avatar, " ".join([keyword, title, plain[:20000]]), bank)
    kw = _norm(keyword).lower() or default_keyword(aid, subject, place, " ".join(
        [title] + list((bank or {}).get("keywords") or [])))
    v = content._vars(profile, place, pl)
    if title:
        h1 = textrules.sentence_case(textrules.strip_dashes(_norm(title)))
    elif bank and "{place}" in bank.get("page_h1", ""):
        h1 = content._fill(bank["page_h1"], v)
    else:
        h1 = "%s in %s" % (subject, place)
    vid = video_id_of(video_id) or video_id_of(video_url)
    given = _norm(slug).lower()
    slug = given if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", given) and len(given) <= 64 else slug_of(kw)
    url = post_url(profile, slug)
    author = _author(profile)
    seconds = cues[-1].end if cues else 0.0
    art: dict = {"slug": slug, "keyword": kw, "place": place, "subject": subject, "avatar": aid,
                 "bank": (bank or {}).get("id") or "", "h1": h1, "url": url, "video_id": vid,
                 "video_url": video_url or (("https://www.youtube.com/watch?v=%s" % vid) if vid else ""),
                 "video_title": _norm(title) or h1, "video_published": _norm(published)[:10],
                 "duration": iso_duration(duration) or iso_duration(seconds if seconds else ""),
                 "author": author, "local_facts": facts_given, "transcript_words": word_count(plain),
                 "owner_notes": owner_facts, "brief_facts": bfacts,
                 "source": "template", "usd": 0.0, "notes": [], "drafting": [], "chapters": []}
    if not plain.strip():
        art.update(seo_title="", meta_description="", intro="", sections=[], faq=[], takeaways=[], internal_links=[],
                   embed="", cta={}, schema=[], word_count=0, topics=[])
        art["problems"] = art["blocking"] = ["there is no transcript, so there is nothing to write the post from"]
        art["warnings"] = []
        return art
    lead_name = author["name"] if author.get("full_name") else ""
    tpl = _template(cues, plain, profile, keyword=kw, place=place, subject=subject, h1=h1, bank=bank,
                    chapters=_chapters_norm(chapters), facts=pfacts, lead_name=lead_name)
    art.update(tpl)
    # The video's chapters, for the site's player and its key moments: the ones given (the video's own, from its
    # YouTube description), else cut from the captions' times; kept only when they pass YouTube's chapter rules.
    chs = _chapters_norm(chapters) or (content.chapters_from_cues(cues) if cues else [])
    art["chapters"] = ([{"start": int(round(t)), "label": n} for t, n in chs]
                       if chs and not ytmeta.check_chapters(chs) else [])
    art["faq"] = _faq(cues, plain, sents, bank, place, paa, pfacts, {s["h2"] for s in tpl["sections"]})
    art["seo_title"] = _seo_title(h1, subject, place, kw)
    art["meta_description"] = _meta(art["intro"], h1)
    if writer is not None:
        _write(art, writer, plain, ground, sents, pfacts, kw, place, aid,
               facts_given + ["(the owner's own words) %s" % x for x in owner_facts] +
               ["(about the business, from its brief) %s" % x for x in bfacts])
    # One table where the topic is a comparison (cash sale or listing, timelines, closing costs), restating the
    # topic bank; and the owner's own closing story, or the visible placeholder, never an invented one.
    art["table"] = content._table(art["bank"]) if art["bank"] else None
    story, story_src = (owner_story, "the owner (notes given with the video)") if owner_story else (
        (_norm(brief_story), "the owner (the business brief)") if _norm(brief_story) else ("", ""))
    if story and content.story_problems(story):
        art["notes"].append("the owner's story was left out (%s), so the placeholder stands" %
                            "; ".join(content.story_problems(story))[:160])
        story, story_src = "", ""
    art["story"] = {"text": story, "source": story_src}
    art["topics"] = topics_of(art, bank, plain)
    art["internal_links"] = _internal_links(profile, aid, slug, place, art["topics"], have)
    art["links_from_site"], art["link_source"] = suggest_site_links(url, kw, art["topics"], site_pages)
    art["pillar_url"], art["pillar_own"] = pillar_url(profile, aid)
    curl = cta_url(profile, aid, slug)
    art["cta"] = {"label": CTA_LABEL, "url": curl,
                  "text": "When you want to see what a cash offer on a house in %s would look like, ask %s. You can "
                          "take it or leave it." % (place, v["business"] if v["business"] != "our company" else "us")}
    art["embed"] = embed_html(vid, art["video_title"])
    art["schema"] = schema_nodes(art, profile, content_url=content_url, today=today)
    art["word_count"] = word_count(page_text(art))
    art["_ground"] = ground.text
    art["_sentences"] = sents
    block, improve, warn = review(art, profile, other_posts=other_posts, testimonials=testimonials)
    art["blocking"], art["problems"], art["warnings"] = block, block + improve, warn
    return art


def _write(art, writer, plain, ground, sents, facts, kw, place, aid, facts_given) -> None:
    card = avatars.card(aid)
    who = "; ".join(x for x in (card.get("situation"), card.get("who"), card.get("wants"), card.get("worries")) if x)
    user = ("Keyword: %s\nPlace: %s\nSeller avatar: %s (%s)\nLocal facts a person gave (the only facts beyond the "
            "transcript):\n%s\n\nTranscript:\n%s" % (kw, place, avatars.name_of(aid), who or "any homeowner",
                                                   "\n".join("- %s" % f for f in facts_given) or "- none",
                                                   plain[:14000]))
    total = 0.0
    try:
        data, usd = writer(WRITER_SYSTEM, user)
    except Exception as exc:  # noqa: BLE001  (a writer that fails leaves the template standing)
        art["notes"].append("the model draft failed (%s), so the post is the template" % type(exc).__name__)
        return
    total += float(usd or 0)
    parts, bad = _from_writer(data, ground, sents, facts)
    if bad and data is not None:
        again = user + "\n\nThese lines broke the rules. Return the whole JSON again with each one fixed from the " \
                       "transcript or left out:\n" + "\n".join("- %s" % b for b in bad[:20])
        try:
            data2, usd2 = writer(WRITER_SYSTEM, again)
            total += float(usd2 or 0)
            parts2, bad2 = _from_writer(data2, ground, sents, facts)
            if parts2:
                parts, bad = parts2, bad2
        except Exception:  # noqa: BLE001
            pass
    art["usd"] = round(total, 5)
    if not parts:
        art["notes"].append("the model draft could not be used, so the post is the template")
        return
    used = []
    for k in ("seo_title", "meta_description", "h1"):
        if parts.get(k):
            art[k] = parts[k]
            used.append(k.replace("_", " "))
    if parts.get("intro") and INTRO_MIN <= word_count(parts["intro"]) <= INTRO_MAX:
        art["intro"] = parts["intro"]
        used.append("intro")
    if len(parts.get("sections") or []) >= 3:
        art["sections"] = parts["sections"]
        used.append("sections")
    if len(parts.get("faq") or []) >= 2:
        art["faq"] = parts["faq"]
        used.append("FAQ")
    if len(parts.get("takeaways") or []) >= 3:
        art["takeaways"] = parts["takeaways"]
        used.append("takeaways")
    art["source"] = "model" if len(used) >= 5 else ("mixed" if used else "template")
    art["drafting"] = used
    if bad:
        art["notes"].append("%d drafted line%s broke a rule and %s left out (%s)" % (
            len(bad), "" if len(bad) == 1 else "s", "was" if len(bad) == 1 else "were", bad[0][:160]))


# ---------------------------------------------------------------------- the checks
def review(art: dict, profile: dict | None = None, *, other_posts: dict | None = None,
           testimonials=None) -> tuple[list[str], list[str], list[str]]:
    """(what must be fixed before the post goes up, what would make it better, what a person should read)."""
    profile = profile or {}
    block: list[str] = []
    improve: list[str] = []
    warn: list[str] = []
    text = page_text(art)
    facts = content.facts_of(profile)
    n = word_count(text)
    if not WORDS_MIN <= n <= WORDS_MAX:
        improve.append("the post is %d words; a post that ranks runs %s to %s (%s)" % (
            n, "{:,}".format(WORDS_MIN), "{:,}".format(WORDS_MAX),
            "film a longer video, add the local facts or answer more of the questions" if n < WORDS_MIN
            else "cut the parts the question does not need"))
    every = "\n".join([text, art.get("seo_title", ""), art.get("meta_description", "")])
    if textrules.has_dash(every):
        block.append("the post uses an em or en dash")
    for p in textrules.common_problems(every):
        if "dash" not in p:
            block.append("the post %s" % p.replace("it ", "", 1))
    seen: set[str] = set()
    for f in content.page_findings(text, facts=facts):
        if f.rule in ("PAGE-EHO", "G-AIWORDS", "G-DASH") or str(f) in seen:
            continue
        seen.add(str(f))
        (block if f.severity == compliance.BLOCK else warn).append(str(f))
    if avatars.AVOID_PROBATE.search(text):
        block.append("BLOCK AVOID-PROBATE: the post says a sale avoids or skips probate")
    m = GUARANTEE.search(text)
    if m:
        block.append("BLOCK GUARANTEE: a guaranteed price or timeline ('%s')" % m.group(0)[:60])
    real = [_norm(t).lower() for t in (testimonials or []) if _norm(t)]
    for s in _sentences(text):
        if TESTIMONIAL.search(s) and not any(r and (r in s.lower() or s.lower() in r) for r in real):
            block.append("the post quotes a review or a past seller ('%s'); only a real, consented one passed in may "
                         "appear" % _clip(s, 90))
            break
    ground = Ground(art.get("_ground") or "")
    if art.get("_ground"):
        for line in _lines_of(art):
            miss = ground.missing(line)
            if miss:
                block.append("states %s, which the transcript, the profile and the local facts never say: '%s'" % (
                    ", ".join(miss[:3]), _clip(line, 110)))
        sents = art.get("_sentences") or []
        for i, s in enumerate(art.get("sections") or []):
            for q in s.get("quotes") or []:
                if not is_quote(q, sents):
                    block.append("section %d quotes '%s', which is not a sentence the video says" % (i + 1, _clip(q, 80)))
    kw = art.get("keyword") or ""
    place = art.get("place") or ""
    title = art.get("seo_title") or ""
    if not title:
        improve.append("there is no SEO title")
    else:
        if len(title) > TITLE_MAX:
            improve.append("the SEO title is %d characters (60 or fewer)" % len(title))
        if place and place.lower() not in title.lower():
            improve.append("the SEO title does not name %s" % place)
    meta = art.get("meta_description") or ""
    if not meta:
        improve.append("there is no meta description")
    elif len(meta) > META_MAX:
        improve.append("the meta description is %d characters (155 or fewer)" % len(meta))
    first100 = " ".join(_words(art.get("intro", ""))[:100])
    for where, t in (("the SEO title", title), ("the H1", art.get("h1", "")), ("the first 100 words", first100)):
        if kw and not has_keyword(t, kw):
            improve.append("the keyword '%s' is not in %s" % (kw, where))
    if kw and not any(has_keyword(s.get("h2", ""), kw) or _overlap(s.get("h2", ""), kw) >= 2
                      for s in art.get("sections") or []):
        improve.append("no question heading carries the keyword '%s'" % kw)
    d = density(text, kw)
    if d >= DENSITY_MAX:
        block.append("the keyword '%s' is %.1f%% of the words; under 2%% reads naturally (Google calls more keyword "
                     "stuffing)" % (kw, 100 * d))
    links = art.get("internal_links") or []
    if len(links) < MIN_LINKS:
        improve.append("%d internal link%s; a post needs %d, one to the pillar page (publish more posts in the "
                       "cluster or list site pages in content.pages)" % (len(links), "" if len(links) == 1 else "s",
                                                                        MIN_LINKS))
    if not any(x.get("kind") == "pillar" for x in links):
        improve.append("no link to the %s pillar page (set business.site or content.pillars)" %
                       avatars.name_of(art.get("avatar") or "general").lower())
    elif not art.get("pillar_own"):
        warn.append("the pillar link is the avatar's landing variant; set content.pillars.%s once the pillar page "
                    "has its own address" % (art.get("avatar") or "general"))
    if other_posts:
        r = content.review_page(text, place, profile, existing=other_posts, key=art.get("url") or art.get("slug") or "this post")
        if r.get("refused"):
            block.append("doorway: %s" % r.get("why"))
    intro_n = word_count(art.get("intro", ""))
    if not INTRO_MIN <= intro_n <= INTRO_MAX:
        improve.append("the opening is %d words; the answer belongs in the first 40 to 100" % intro_n)
    if OPENERS.search(art.get("intro", "")):
        improve.append("the opening clears its throat; start with the answer")
    secs = art.get("sections") or []
    if len(secs) < 3:
        improve.append("%d section%s; a post that answers a question well has 3 to 8" % (len(secs), "" if len(secs) == 1 else "s"))
    asked = sum(1 for s in secs if str(s.get("h2", "")).rstrip().endswith("?"))
    if secs and asked < (len(secs) * 3 + 3) // 4:
        improve.append("%d of %d headings are questions; AI answers lift question headings" % (asked, len(secs)))
    generic = [i + 1 for i, s in enumerate(secs) if s.get("h2") in GENERIC_H2]
    if generic:
        improve.append("heading%s %s %s generic; rename %s with the question that part answers" % (
            "" if len(generic) == 1 else "s", ", ".join(str(x) for x in generic), "is" if len(generic) == 1 else "are",
            "it" if len(generic) == 1 else "them"))
    long = sum(1 for s in secs for p in re.split(r"\n\s*\n", s.get("body", "")) if word_count(p) > PARA_MAX)
    if long:
        improve.append("%d paragraph%s run over %d words; break %s up" % (long, "" if long == 1 else "s", PARA_MAX,
                                                                     "it" if long == 1 else "them"))
    if not art.get("video_id"):
        improve.append("there is no video to embed (pass the YouTube link)")
    elif not art.get("video_published"):
        improve.append("the video's upload date is unknown, so the VideoObject has no uploadDate (pass published)")
    author = art.get("author") or {}
    if not author.get("name"):
        improve.append("there is no author: set business.owner_name in the inbound profile (a real person signs "
                       "every post)")
    elif not author.get("full_name"):
        improve.append("the author box shows only a first name; set business.owner_name to the owner's full name")
    if not art.get("url"):
        improve.append("business.site is not set, so the post has no address and the links have nowhere to point")
    if art.get("story") is not None and not (art.get("story") or {}).get("text"):
        improve.append("the first-hand story is still the placeholder: replace it with a real closing story from the "
                       "owner (a 'Story:' line in the notes, or the business brief), never an invented one")
    out_b, out_i = [], []
    for x in block:
        if x not in out_b:
            out_b.append(x)
    for x in improve:
        if x not in out_i:
            out_i.append(x)
    return out_b, out_i, warn


def problems(art: dict, profile: dict | None = None, *, other_posts: dict | None = None, testimonials=None) -> list[str]:
    """Everything wrong with a post, what blocks it first."""
    b, i, _ = review(art, profile, other_posts=other_posts, testimonials=testimonials)
    return b + i


def public(art: dict) -> dict:
    """The article without the private copies the checks read (the transcript)."""
    return {k: v for k, v in art.items() if not k.startswith("_")}


# ---------------------------------------------------------------------- the files
def markdown(art: dict) -> str:
    out = ["---", "title: %s" % art.get("seo_title", ""), "description: %s" % art.get("meta_description", ""),
           "slug: %s" % art.get("slug", ""), "keyword: %s" % art.get("keyword", ""), "---", "",
           "# %s" % art.get("h1", ""), "", art.get("intro", ""), ""]
    if art.get("embed"):
        out += [art["embed"], ""]
    after = _table_after(art)
    for i, s in enumerate(art.get("sections") or []):
        out += ["## %s" % s.get("h2", ""), ""]
        for p in re.split(r"\n\s*\n", s.get("body", "")):
            if p.strip():
                out += [p.strip(), ""]
        for q in s.get("quotes") or []:
            out += ["> %s" % q, ""]
        if i == after:
            out += content._md_table(art["table"])
    if story_line(art):
        out += ["_%s_" % story_line(art), ""]
    if art.get("faq"):
        out += ["## Questions people ask", ""]
        for f in art["faq"]:
            out += ["### %s" % f["q"], "", f["a"], ""]
    if art.get("takeaways"):
        out += ["## Key takeaways", ""] + ["- %s" % t for t in art["takeaways"]] + [""]
    if art.get("internal_links"):
        out += ["## Related guides", ""] + ["- [%s](%s)" % (x["anchor"], x["url"]) for x in art["internal_links"]] + [""]
    cta = art.get("cta") or {}
    if cta.get("text"):
        out += ["%s [%s](%s)" % (cta["text"], cta.get("label") or CTA_LABEL, cta.get("url") or ""), ""]
    a = art.get("author") or {}
    if a.get("bio"):
        out += ["---", "", "**About the author.** %s" % a["bio"], ""]
    return "\n".join(out).rstrip() + "\n"


def html(art: dict, *, with_schema: bool = True, standalone: bool = False) -> str:
    """The post as HTML for the site. The fragment (standalone False) is what goes in the editor: the theme
    prints the title, so the H1 is left out; the structured data rides at the end."""
    e = lambda t: _html.escape(str(t or ""), quote=True)  # noqa: E731
    parts = ["<p>%s</p>" % e(art.get("intro", ""))]
    if art.get("embed"):
        parts.append('<figure class="video">%s</figure>' % art["embed"])
    after = _table_after(art)
    for i, s in enumerate(art.get("sections") or []):
        parts.append("<h2>%s</h2>" % e(s.get("h2", "")))
        for p in re.split(r"\n\s*\n", s.get("body", "")):
            if p.strip():
                parts.append("<p>%s</p>" % e(p.strip()))
        for q in s.get("quotes") or []:
            parts.append("<blockquote><p>%s</p></blockquote>" % e(q))
        if i == after:
            tb = art["table"]
            parts.append("<table><caption>%s</caption><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (
                e(tb["title"]), "".join("<th>%s</th>" % e(h) for h in tb["head"]),
                "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % e(c) for c in r) for r in tb["rows"])))
    if story_line(art):
        parts.append('<p class="story"><em>%s</em></p>' % e(story_line(art)))
    if art.get("faq"):
        parts.append("<h2>Questions people ask</h2>")
        for f in art["faq"]:
            parts.append("<h3>%s</h3>\n<p>%s</p>" % (e(f["q"]), e(f["a"])))
    if art.get("takeaways"):
        parts.append("<h2>Key takeaways</h2>\n<ul>\n%s\n</ul>" % "\n".join("<li>%s</li>" % e(t) for t in art["takeaways"]))
    if art.get("internal_links"):
        parts.append("<h2>Related guides</h2>\n<ul>\n%s\n</ul>" % "\n".join(
            '<li><a href="%s">%s</a></li>' % (e(x["url"]), e(x["anchor"])) for x in art["internal_links"]))
    cta = art.get("cta") or {}
    if cta.get("text"):
        parts.append('<p class="cta">%s <a href="%s">%s</a></p>' % (e(cta["text"]), e(cta.get("url")),
                                                                   e(cta.get("label") or CTA_LABEL)))
    a = art.get("author") or {}
    if a.get("bio"):
        parts.append('<div class="author-box"><p><strong>About the author.</strong> %s</p></div>' % e(a["bio"]))
    if with_schema:
        parts += [schema_ld.script_tag(n) for n in art.get("schema") or []]
    body = "\n".join(parts) + "\n"
    if not standalone:
        return body
    return ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<title>%s</title>\n'
            '<meta name="description" content="%s">\n<link rel="canonical" href="%s">\n</head>\n<body>\n<article>\n'
            '<h1>%s</h1>\n%s</article>\n</body>\n</html>\n' % (e(art.get("seo_title")), e(art.get("meta_description")),
                                                              e(art.get("url")), e(art.get("h1")), body))


# ---------------------------------------------------------------------- the post for an Astro site that plays the video
# The site's own topic words (its blog filter groups the posts that share one): by topic bank, else by avatar.
SITE_TAGS = {"probate": ["inherited property", "probate"], "inherited": ["inherited property"],
             "belongings": ["inherited property"], "as_is": ["as-is", "repairs"],
             "tenants": ["landlord", "rental property"], "relocation": ["relocation"], "divorce": ["divorce"],
             "foreclosure": ["foreclosure"], "liens": ["tax lien"]}
SITE_TAGS_AVATAR = {"inherited": ["inherited property"], "repairs": ["as-is", "repairs"],
                    "landlord": ["landlord", "rental property"], "vacant": ["vacant property"],
                    "moving": ["relocation"], "coowned": ["co-owned property"], "deadline": ["selling", "cash offer"],
                    "general": ["selling", "cash offer"]}


def site_tags(art: dict) -> list[str]:
    """At most five tags in the site's own topic words, then the post's place."""
    out = list(SITE_TAGS.get(art.get("bank") or "") or SITE_TAGS_AVATAR.get(art.get("avatar") or "general")
               or SITE_TAGS_AVATAR["general"])
    place = _norm(art.get("place")).lower()
    if place and place != "your area":
        out.append(place)
    return list(dict.fromkeys(t for t in out if t))[:5]


def site_chapters(art: dict) -> list[dict]:
    """The chapters the site's player shows ([{start, label}], whole seconds), only when they pass YouTube's
    chapter rules (the first at 0:00, at least 3, each 10 seconds after the one before); else none."""
    chs = []
    for c in art.get("chapters") or []:
        try:
            chs.append((float(c.get("start")), textrules.strip_dashes(_norm(c.get("label")))[:80]))
        except (TypeError, ValueError, AttributeError):
            return []
    if not chs or ytmeta.check_chapters(chs) or any(not n for _, n in chs):
        return []
    return [{"start": int(round(t)), "label": n} for t, n in chs]


def _yj(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def _local(url: str, profile: dict) -> str:
    """A link into the business's own site as a path, so it works on a preview build as well."""
    site = site_of(profile)
    u = str(url or "")
    if site and u.startswith(site):
        return u[len(site):] or "/"
    return u


def astro(art: dict, profile: dict, *, day: date | None = None, hero: str = "", tags=None) -> str:
    """The post for an Astro blog whose collection has a `video` block (the site repo's docs/VIDEO-POSTS.md): the
    video's own fields ride in the frontmatter, so the site's layout puts the player under the headline and writes
    the VideoObject markup and the chapters; the body is the article without the headline, the embed, the call to
    action and the author box, which the layout prints itself. The owner's closing story still to come rides as an
    HTML comment, so it never shows on the page and the person releasing the post still sees it. One JSON value a
    line, which YAML reads and inbound/articles.parse_frontmatter reads back."""
    b = (profile or {}).get("business") or {}
    author = _norm(((profile or {}).get("blog") or {}).get("author") or b.get("name") or "")
    day = day or date.today()
    h1 = art.get("h1", "")
    fm = ["---", "title: %s" % _yj(h1)]
    if art.get("seo_title") and art["seo_title"] != h1:
        fm.append("metaTitle: %s" % _yj(art["seo_title"]))
    fm += ["description: %s" % _yj(art.get("meta_description", "")), "pubDate: %s" % day.isoformat()]
    if hero:
        fm.append("heroImage: %s" % _yj(hero))
    fm.append("tags: %s" % _yj(list(site_tags(art) if tags is None else tags)))
    if author:
        fm.append("author: %s" % _yj(author))
    vid = art.get("video_id") or ""
    if vid:
        v = {"youtubeId": vid, "uploadDate": (_norm(art.get("video_published")) or day.isoformat())[:10],
             "duration": art.get("duration") or ""}
        if _norm(art.get("video_title")) and _norm(art.get("video_title")) != _norm(h1):
            v["title"] = _norm(art["video_title"])
        chs = site_chapters(art)
        if chs:
            v["chapters"] = chs
        fm.append("video: %s" % _yj(v))
    fm.append("---")
    out = [art.get("intro", ""), ""]
    after = _table_after(art)
    for i, s in enumerate(art.get("sections") or []):
        out += ["## %s" % s.get("h2", ""), ""]
        for p in re.split(r"\n\s*\n", s.get("body", "")):
            if p.strip():
                out += [p.strip(), ""]
        for q in s.get("quotes") or []:
            out += ["> %s" % q, ""]
        if i == after:
            out += content._md_table(art["table"])
    if art.get("story") is not None:
        st = _norm((art.get("story") or {}).get("text"))
        out += ["_%s_" % st, ""] if st else ["<!-- %s -->" % content.STORY_SLOT, ""]
    if art.get("faq"):
        out += ["## Questions people ask", ""]
        for f in art["faq"]:
            out += ["### %s" % f["q"], "", f["a"], ""]
    if art.get("takeaways"):
        out += ["## Key takeaways", ""] + ["- %s" % t for t in art["takeaways"]] + [""]
    if art.get("internal_links"):
        out += ["## Related guides", ""] + ["- [%s](%s)" % (x["anchor"], _local(x["url"], profile))
                                            for x in art["internal_links"]] + [""]
    return "\n".join(fm) + "\n\n" + "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------------- the flywheel pack
def neutral_subject(art: dict) -> str:
    return NEUTRAL.get(art.get("avatar") or "general", NEUTRAL["general"])


def _public_lines(lines: list[str], channel: str, n: int, facts: dict | None = None, extra: dict | None = None) -> list[str]:
    out = []
    for s in lines:
        if len(out) >= n:
            break
        if s in out or DANGLING.match(s) or s.endswith("?") or not 6 <= word_count(s) <= 30:
            continue
        if compliance.blocking(compliance.check(s, channel, facts=facts, extra=extra)) or textrules.common_problems(s):
            continue
        if compliance.META_ATTRIBUTE.search(s) or compliance.META_IMPLIED.search(s) or compliance.YOU_CANT_AFFORD.search(s):
            continue
        if compliance.LIST_WORDS.search(s) or textrules.PHONE.search(s) or textrules.URL.search(s):
            continue
        out.append(s)
    return out


def _says_reader_is_in(text: str) -> bool:
    return bool(compliance.META_ATTRIBUTE.search(text) or compliance.META_IMPLIED.search(text)
                or compliance.YOU_CANT_AFFORD.search(text))


def link_angle(art: dict) -> dict:
    """Which of the link builder's prospect kinds this post fits, from what it is about."""
    t = " ".join(art.get("topics") or []) + " " + str(art.get("keyword") or "")
    low = t.lower()
    kinds, why = [], []
    if re.search(r"probate|estate|inherit|executor|heir|personal representative|family house", low):
        kinds += ["resource_page", "partner"]
        why.append("estate and probate resource pages, and estate attorneys and estate sale companies, point people "
                   "to plain guides like this")
    if re.search(r"mov|relocat|downsiz|senior", low):
        kinds += ["partner", "resource_page"]
        why.append("senior move managers and moving resource pages share guides on selling before a move")
    if re.search(r"tenant|landlord|rental|lease", low):
        kinds += ["partner"]
        why.append("property managers send owners who want out to guides like this")
    if re.search(r"repair|as is|as-is|condition|fixer|needs work", low):
        kinds += ["resource_page"]
        why.append("home repair help pages list guides on selling a house that needs work")
    if art.get("kind") == "data" or any(re.search(r"\d", f) for f in art.get("local_facts") or []):
        kinds.insert(0, "data_story")
        why.insert(0, "it carries local figures with a source, which a local reporter can use")
    if art.get("video_id"):
        kinds.append("podcast")
        why.append("the video shows the owner can explain this on camera, which a local show looks for")
    out = []
    for k in kinds:
        if k in LINK_KINDS and k not in out:
            out.append(k)
    return {"kinds": out or ["resource_page"], "why": why or ["a plain local guide is what resource pages link to"]}


def pack(art: dict, transcript, profile: dict, *, have=None, shorts: int = 3) -> dict:
    """The pieces around the post: a Business Profile post, three social captions, a newsletter paragraph, the
    Shorts, a new first line for the YouTube description, the links to add from older pages, and the link angle."""
    profile = profile or {}
    if isinstance(transcript, list):
        cues = transcript
    else:
        cues, _ = content.parse_captions(transcript or "")
    place = art.get("place") or ""
    url = art.get("url") or ""
    slug = art.get("slug") or "post"
    facts = content.facts_of(profile)
    neutral = neutral_subject(art)
    lines = list(art.get("takeaways") or []) + [s for sec in art.get("sections") or [] for s in _sentences(sec.get("body"))]
    problems_: list[str] = []
    gbp_lines = _public_lines(lines, "gbp_post", 2, facts, {"has_cta_button": True})
    gbp_text = "New on our website: a plain guide and video for homeowners in %s on %s. %s" % (
        place, neutral, " ".join(gbp_lines))
    gbp_text = _norm(gbp_text)[:1400]
    gbp_find = compliance.check(gbp_text, "gbp_post", facts=facts, extra={"has_cta_button": True})
    gbp = {"text": gbp_text, "button": "LEARN_MORE",
           "url": ytmeta.utm(url, source="gbp", medium="organic", campaign=slug) if url else "",
           "checks": [str(f) for f in gbp_find], "ok": not compliance.blocking(gbp_find)}
    soc_lines = _public_lines(lines, "social_post", 2, facts)
    hook = "How does %s work in %s?" % (neutral, place)
    fb = "%s We filmed a short video on it and wrote it up as a guide. %s The full guide and the video: %s" % (
        hook, " ".join(soc_lines), ytmeta.utm(url, source="facebook", medium="social", campaign=slug) if url else "")
    ig = "%s %s The full guide and the video are on our website (link in our profile). #%s #homesellers #realestate" % (
        hook, " ".join(soc_lines), re.sub(r"[^A-Za-z0-9]", "", place) or "local")
    li = "New guide for homeowners in %s, and for the attorneys, agents and families who help them: %s. %s %s" % (
        place, art.get("h1", "").rstrip("."), " ".join(soc_lines[:1]),
        ytmeta.utm(url, source="linkedin", medium="social", campaign=slug) if url else "")
    social = {}
    for name, text in (("facebook", fb), ("instagram", ig), ("linkedin", li)):
        text = _norm(text)
        f = compliance.check(text, "social_post", facts=facts)
        flagged = _says_reader_is_in(text)
        social[name] = {"text": text, "checks": [str(x) for x in f] + (
            ["BLOCK SAYS-READER: says or implies the reader is in a hard situation"] if flagged else []),
            "ok": not compliance.blocking(f) and not flagged}
    news_lines = _public_lines(lines, "email", 2, facts)
    news_link = ytmeta.utm(url, source="newsletter", medium="email", campaign=slug) if url else ""
    news = ("This week we filmed a short video on %s in %s, and the written guide is up on our website. %s Read it "
            "here: %s\n\nP.S. Know someone with a question about a house? Send them the guide." % (
                neutral, place, " ".join(news_lines), news_link or "(the post's link)"))
    # The post's own address may carry its topic in the path; the words around it are what the rules read.
    nf = compliance.check(news.replace(news_link, (site_of(profile) or "https://example.com") + "/") if news_link
                          else news, "email", facts=facts)
    newsletter = {"text": news, "checks": [str(x) for x in nf], "ok": not compliance.blocking(nf)}
    if cues:
        cut = content.shorts_from_cues(cues, profile, top=max(1, int(shorts)), place=place)
        short_out = {"clips": [{"n": c["n"], "start": content.stamp(c["start"]), "end": content.stamp(c["end"]),
                                "hook": c["hook"], "lead": c["copy"]["lead"]} for c in cut["clips"]], "note": ""}
    else:
        short_out = {"clips": [], "note": "the transcript has no times; post the VTT or SRT for Shorts with in and out times"}
    first_line = "Read the full guide for %s: %s" % (place, ytmeta.utm(url, source="youtube", medium="video",
                                                                      campaign=slug)) if url else ""
    yt_checks = textrules.common_problems(first_line) if first_line else ["no post address yet (set business.site)"]
    links_add = []
    # Links from the site's own pages first (linkgraph's real sentences and word-for-word anchors), then the
    # business's own posts on the same topic or avatar (the link map without linkgraph).
    for x in art.get("links_from_site") or []:
        if len(links_add) >= 5:
            break
        if x.get("source") and x["source"] != url:
            links_add.append({"from": x["source"], "to": url, "anchor": x["anchor"],
                              "why": "a sentence on that page already says it: '%s'" % _clip(x.get("sentence") or "", 120)})
    purl, own = pillar_url(profile, art.get("avatar") or "general")
    if purl and own and not any(y["from"] == purl for y in links_add):
        links_add.append({"from": purl, "to": url, "anchor": art.get("h1", "")[:1].lower() + art.get("h1", "")[1:],
                          "why": "the pillar page links to every post in its cluster"})
    tset = set(art.get("topics") or [])
    for r in have or []:
        if len(links_add) >= 5:
            break
        if r.get("slug") == slug or not str(r.get("url") or "").startswith("http") or \
                any(y["from"] == r["url"] for y in links_add):
            continue
        shared = tset & set(r.get("topics") or [])
        if r.get("avatar") == art.get("avatar") or shared:
            links_add.append({"from": r["url"], "to": url, "anchor": art.get("keyword") or art.get("h1", ""),
                              "why": ("shares the topic '%s'" % sorted(shared)[0]) if shared else "same seller avatar"})
    for x in (gbp, newsletter, *social.values()):
        if not x["ok"]:
            problems_.append("a pack piece breaks a rule: %s" % "; ".join(c for c in x["checks"] if c.startswith("BLOCK"))[:200])
    return {"gbp_post": gbp, "social": social, "newsletter": newsletter, "shorts": short_out,
            "youtube_first_line": {"line": first_line, "checks": yt_checks,
                                   "note": "make this the first line of the video's description; keep the offer link as "
                                           "the second"},
            "links_to_add": links_add, "link_angle": link_angle(art), "problems": problems_}


def pack_markdown(art: dict, pk: dict) -> str:
    out = ["# The pieces around: %s" % art.get("h1", ""), ""]
    g = pk["gbp_post"]
    out += ["## Business Profile post (button: Learn more, %s)" % (g.get("url") or "the post's link"), "", g["text"], ""]
    for name in ("facebook", "instagram", "linkedin"):
        out += ["## %s" % name.capitalize(), "", pk["social"][name]["text"], ""]
    out += ["## Newsletter paragraph (your own list)", "", pk["newsletter"]["text"], ""]
    out += ["## YouTube description, new first line", "", pk["youtube_first_line"]["line"] or "(no post address yet)",
            "", pk["youtube_first_line"]["note"], ""]
    out += ["## Shorts", ""]
    if pk["shorts"]["clips"]:
        out += ["- %s to %s: %s" % (c["start"], c["end"], c["hook"]) for c in pk["shorts"]["clips"]]
    else:
        out.append(pk["shorts"]["note"])
    out += ["", "## Links to add from older pages", ""]
    out += ["- On %s, link '%s' to %s (%s)" % (x["from"], x["anchor"], x["to"] or "the post", x["why"])
            for x in pk["links_to_add"]] or ["- None yet: this is the first post in its cluster."]
    la = pk["link_angle"]
    out += ["", "## Link angle", "", "Prospect kinds: %s." % ", ".join(k.replace("_", " ") for k in la["kinds"]),
            ""] + ["- %s" % w for w in la["why"]]
    return "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------------- the published-assets record
def data_dir(override=None) -> Path:
    """The inbound data dir: INBOUND_DATA_DIR, else AGENTS_DATA_DIR/inbound, else the checkout's output/agents/
    inbound, else ~/SiftStack/inbound for a skill (the same order inbound/history.py uses)."""
    if override:
        return Path(override)
    base = os.environ.get("INBOUND_DATA_DIR") or ""
    if base:
        return Path(base)
    if os.environ.get("AGENTS_DATA_DIR"):
        return Path(os.environ["AGENTS_DATA_DIR"]) / "inbound"
    root = Path(__file__).resolve().parents[2]
    if (root / "src" / "agents").is_dir():
        return root / "output" / "agents" / "inbound"
    return Path.home() / "SiftStack" / "inbound"


def store_path(data_dir_=None) -> Path:
    return data_dir(data_dir_) / "videoblog" / "posts.json"


def _load(data_dir_=None) -> dict:
    p = store_path(data_dir_)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"posts": {}}
    return d if isinstance(d, dict) and isinstance(d.get("posts"), dict) else {"posts": {}}


def _save(d: dict, data_dir_=None) -> None:
    p = store_path(data_dir_)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".posts-", suffix=".json", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1, sort_keys=True)
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def records(data_dir=None) -> list[dict]:
    """Every post the record holds, drafts and published, newest first."""
    rows = list(_load(data_dir)["posts"].values())
    return sorted(rows, key=lambda r: (str(r.get("published") or ""), str(r.get("created") or "")), reverse=True)


def record(slug: str, data_dir=None) -> dict | None:
    return _load(data_dir)["posts"].get(str(slug or ""))


def find_video(video_id: str, data_dir=None) -> dict | None:
    if not video_id:
        return None
    return next((r for r in records(data_dir) if r.get("video_id") == video_id), None)


def free_slug(slug: str, video_id: str = "", data_dir=None) -> str:
    """The slug this video's post may use: slug itself when the record holds nothing there, holds this same
    video's post, or holds an unpublished draft that names no video; else slug-2, slug-3 and so on. So a second
    video on the same search never takes over the first one's record, and a live post's URL never moves to
    another video. A post that names no video never takes over one that does."""
    posts = _load(data_dir)["posts"]
    base = str(slug or "").strip("-") or "post"
    vid = str(video_id or "")

    def free(s: str) -> bool:
        rec = posts.get(s)
        if not rec:
            return True
        held = str(rec.get("video_id") or "")
        if held:
            return held == vid
        return rec.get("status") != "published"
    for n in range(1, 100):
        s = base if n == 1 else "%s-%d" % (base[:60 - len(str(n)) - 1].rstrip("-"), n)
        if free(s):
            return s
    return "%s-%s" % (base[:40].rstrip("-"), re.sub(r"[^a-z0-9]+", "", vid.lower()) or "x")


def save_draft(art: dict, data_dir=None, *, kind: str = "guide", gbp_post: dict | None = None) -> dict:
    """The post recorded as a draft (a published one keeps its live URL and status). gbp_post is the pack's
    Business Profile post: kept with the record, it is what mark_published hands to the post stage."""
    d = _load(data_dir)
    slug = art.get("slug") or "post"
    old = d["posts"].get(slug) or {}
    rec = dict(old)
    rec.update({"slug": slug, "title": art.get("h1") or old.get("title") or slug, "planned_url": art.get("url") or "",
                "kind": kind if kind in KINDS else "guide", "topics": list(art.get("topics") or []),
                "avatar": art.get("avatar") or "general", "keyword": art.get("keyword") or "",
                "video_id": art.get("video_id") or old.get("video_id") or "", "video_url": art.get("video_url") or "",
                "word_count": art.get("word_count") or 0, "updated": _now()})
    if gbp_post and gbp_post.get("ok") and gbp_post.get("text"):
        rec["gbp_post"] = {"text": str(gbp_post["text"]), "button": str(gbp_post.get("button") or "LEARN_MORE")}
    rec.setdefault("created", _now())
    rec.setdefault("status", "draft")
    rec.setdefault("url", "")
    rec.setdefault("published", "")
    d["posts"][slug] = rec
    _save(d, data_dir)
    return rec


def mark_published(slug: str, url: str, data_dir=None, *, title: str = "", kind: str = "", topics=None,
                   avatar: str = "", published: str = "") -> dict:
    """Records a post's live URL (the link builder offers it from then on). A slug the record does not hold is
    added, so a post published by hand counts too."""
    u = str(url or "").strip()
    if not u.startswith(("http://", "https://")):
        raise ValueError("a live URL starts with http:// or https://")
    d = _load(data_dir)
    s = str(slug or "").strip() or slug_of(u.rstrip("/").rsplit("/", 1)[-1])
    rec = dict(d["posts"].get(s) or {})
    rec.setdefault("slug", s)
    rec.setdefault("created", _now())
    rec["title"] = _norm(title) or rec.get("title") or s.replace("-", " ").capitalize()
    rec["kind"] = kind if kind in KINDS else (rec.get("kind") or "guide")
    if topics is not None:
        rec["topics"] = [_norm(t).lower() for t in topics if _norm(t)]
    rec.setdefault("topics", [w for w in s.split("-") if w and w not in STOP])
    rec["avatar"] = avatar if (avatar in avatars.ORDER or avatar == avatars.GENERAL) else (rec.get("avatar") or "general")
    rec["url"] = u
    rec["status"] = "published"
    rec["published"] = (_norm(published)[:10] or rec.get("published") or date.today().isoformat())
    rec["updated"] = _now()
    d["posts"][s] = rec
    _save(d, data_dir)
    hand_off(rec, data_dir)
    return rec


def ready_post(rec: dict) -> tuple[dict | None, str]:
    """The Business Profile post a published blog post hands to the post stage (COMMON_R4 contract 6): the pack's
    post text kept with the record, else one line naming the post in neutral words; no phone, email, social handle
    or link in the text (the post's button carries the link), under POST_READY_MAX characters, and it must pass the
    gbp_post rules. (None, why) when it cannot."""
    url = str(rec.get("url") or "")
    title = _norm(rec.get("title") or "")
    text = _norm(((rec.get("gbp_post") or {}).get("text")) or "")
    if not text:
        text = "New on our website: a plain guide and video for homeowners on %s." % NEUTRAL.get(
            rec.get("avatar") or "general", NEUTRAL["general"])
    for rx in (textrules.EMAIL, textrules.URL, compliance.HANDLE, textrules.PHONE):    # email first: URL eats its domain
        text = _norm(rx.sub(" ", text))
    text = re.sub(r"\s+([.,;:!?])", r"\1", text).strip()
    if len(text) >= POST_READY_MAX:
        text = _clip(text, POST_READY_MAX - 2).rstrip(".") + "."
    found = compliance.check(text, "gbp_post", extra={"has_cta_button": True})
    if compliance.blocking(found):
        return None, "the post text breaks a Business Profile rule (%s)" % "; ".join(
            str(f) for f in compliance.blocking(found))[:200]
    slug = str(rec.get("slug") or "")
    return {"text": text, "url": ytmeta.utm(url, source="gbp", medium="organic", campaign=slug) if url else "",
            "title": title, "slug": slug, "button": "LEARN_MORE", "checks": [str(f) for f in found]}, ""


def hand_off(rec: dict, data_dir=None) -> int | None:
    """Saves a published post's Business Profile post for the post stage, once per post: history.add_draft(
    "post_ready", subject=<post url>, body={"text", "url", "title", "slug", ...}). Only into the inbound history
    this record lives beside (a record kept elsewhere, as a test's, hands nothing over), and never twice for one
    slug (a corrected link is not a second post). Returns the draft id, or None."""
    if rec.get("post_ready_draft") or not str(rec.get("url") or "").startswith("http"):
        return None
    try:
        from . import history
    except ImportError:
        return None
    try:
        if data_dir and Path(data_dir).resolve() != Path(history.data_dir()).resolve():
            return None
        body, why = ready_post(rec)
        if body is None:
            rec["post_ready_note"] = why
            did = None
        else:
            did = history.add_draft("post_ready", str(rec["url"]), body)
            rec["post_ready_draft"] = did
        d = _load(data_dir)
        if rec.get("slug") in d["posts"]:
            d["posts"][rec["slug"]].update({k: rec[k] for k in ("post_ready_draft", "post_ready_note") if k in rec})
            _save(d, data_dir)
        return did
    except Exception:  # noqa: BLE001  (a store that cannot be written never undoes the publish)
        return None


def set_wp(slug: str, wp_id, link: str = "", data_dir=None) -> dict | None:
    d = _load(data_dir)
    rec = d["posts"].get(slug)
    if rec is None:
        return None
    rec["wp_id"], rec["wp_link"], rec["updated"] = wp_id, link or "", _now()
    _save(d, data_dir)
    return rec


def assets(data_dir=None) -> list[dict]:
    """Every post and video page the business has published (a live URL), newest first, in the shape the link
    builder reads: url, title, kind, topics, avatar, published."""
    out = []
    for r in records(data_dir):
        url = str(r.get("url") or "")
        if r.get("status") != "published" or not url.startswith(("http://", "https://")):
            continue
        out.append({"url": url, "title": r.get("title") or url, "kind": r.get("kind") if r.get("kind") in KINDS else "guide",
                    "topics": list(r.get("topics") or []), "avatar": r.get("avatar") or "general",
                    "published": str(r.get("published") or "")[:10]})
    return sorted(out, key=lambda a: a["published"], reverse=True)


def best_asset(items: list[dict]) -> dict | None:
    """The published asset most worth a link push: local data first, then a guide, then the newest."""
    rank = {"data": 0, "guide": 1, "video": 2, "page": 3}
    live = [a for a in items or [] if str(a.get("url") or "").startswith("http")]
    if not live:
        return None
    newest = sorted(live, key=lambda a: str(a.get("published") or ""), reverse=True)
    return sorted(newest, key=lambda a: rank.get(a.get("kind"), 4))[0]


def due_drafts(days: int = DRAFT_DAYS, today: date | None = None, data_dir=None) -> list[dict]:
    """Drafts not marked published this many days after they were made."""
    today = today or date.today()
    out = []
    for r in records(data_dir):
        if r.get("status") == "published":
            continue
        try:
            made = datetime.strptime(str(r.get("created") or "")[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        if (today - made) >= timedelta(days=days):
            out.append(dict(r, age_days=(today - made).days))
    return out
