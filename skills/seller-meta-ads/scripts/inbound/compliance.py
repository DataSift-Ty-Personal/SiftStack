"""Seller copy rules by channel: what blocks a draft and what sends it to a person first.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

Every inbound draft (an ad, a post, a page, an email, a review request or reply) passes check(text,
channel) before anyone sees it. Each finding is (rule id, severity, message, the words that matched):
BLOCK fails the draft outright, WARN goes to a person. The rules come from three places, kept in sync:
the house voice rules and QA scripts, SiftStack's seller texting agent (never name the
list, the seller should feel found, not targeted), and the platforms' own policies (Meta's personal
attributes policy and Special Ad Category for housing, Google's ad editorial rules and Business Profile
post rules, Google's review policy and the FTC rule on fake reviews, fair housing, CAN-SPAM, the TCPA,
and state foreclosure-rescue laws).

Channels: sms, email, email_subject, landing_page, meta_ad, meta_headline, google_ad, gbp_post,
gbp_name, gbp_description, review_request, review_reply, testimonial, video_title, social_post. Inbound
channels (search ads, pages, posts) may describe a situation in neutral words because the reader searched
for it; outbound channels never do. The Business Profile rules follow the local SEO playbook's checks
(docs/inbound/local-seo-playbook.md): a name carrying a place or a sales phrase is
an owner decision, a description or custom service carries no link, phone, price or discount.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import textrules

BLOCK, WARN = "BLOCK", "WARN"
OUTBOUND = {"sms", "email", "email_subject", "meta_ad", "meta_headline"}
PUBLIC = {"gbp_post", "gbp_description", "review_reply", "social_post", "landing_page", "video_title", "testimonial"}
ADS = {"meta_ad", "meta_headline", "google_ad"}
LIMITS = {"sms": 320, "gbp_post": 1500, "review_reply_words": 80, "review_request_sms_words": 60,
          "review_request_email_words": 120, "email_subject": 40, "meta_headline": 40, "meta_hook": 125}


@dataclass
class Finding:
    rule: str
    severity: str
    message: str
    matched: str = ""

    def __str__(self) -> str:
        return "%s %s: %s%s" % (self.severity, self.rule, self.message, (" ('%s')" % self.matched) if self.matched else "")


LIST_WORDS = re.compile(
    r"\b(foreclos\w*|auction\w*|probate|decedent|inherit\w*|estate sale|obituar\w*|passed away|deceased|widow\w*|"
    r"tax (lien|sale|bill|delinq\w*)|delinquen\w*|lien\w*|code violation\w*|condemn\w*|evict\w*|divorc\w*|"
    r"bankrupt\w*|behind on|pre-?foreclosure|trustee sale|distress\w*|default\w*|vacant|public record\w*|"
    r"court (record|filing)\w*)\b", re.I)
MONEY = re.compile(r"(\$\s?\d[\d,]*(\.\d+)?\s*(k|K|m|M)?)|(\b\d[\d,]*\s*(k|K)\b)|(\b\d[\d,]*\s*(thousand|grand|million)\b)")
PRICE_CLAIM = re.compile(r"\b(highest (price|offer)|top dollar|full (market )?value|best (price|offer) (guaranteed|in town)|"
                         r"guarantee(d)? (offer|price|sale|to buy|cash)|more than (any|a) realtor|beat any offer)\b", re.I)
RESCUE = re.compile(r"\b((stop|avoid|halt|prevent|delay|postpone) (the |your |a )?(foreclosure|auction|sale date|trustee sale)|"
                    r"save your (home|house)|keep your (home|house)|foreclosure (relief|rescue|help))\b", re.I)
URGENCY = re.compile(r"\b(act now|limited time|offer expires|expires (today|tonight|soon|friday|monday)|today only|"
                     r"don'?t wait|hurry|last chance|only \d+ (spots|left)|before it'?s too late|time is running out)\b", re.I)
BOT = re.compile(r"\b(i'?m an? (ai|bot|robot|automated|assistant)|this is an automated|as an ai|i am not a (real )?person|"
                 r"i'?m a real person)\b", re.I)
FAIR_HOUSING = re.compile(r"\b(seniors?|elderly|retirees?|widows?|widowers?|divorced|single (mom|mother|dad|parent)s?|"
                          r"disabled|handicapped|christian|jewish|muslim|church[- ]?going|family neighborhood|"
                          r"exclusive (neighborhood|community)|perfect for (families|couples)|no kids|adults only|"
                          r"(white|black|hispanic|asian) (neighborhood|area|community))\b", re.I)
SPAM = re.compile(r"\b(free|no cost|risk[- ]free|no obligation|guarantee\w*|act now|limited time|hurry|last chance|"
                  r"expires today|amazing|incredible|secret|unlimited|instant\w*|click here|buy now|call now|"
                  r"dear friend|make money|fast cash|quick cash|extra income|passive income|get rich|work from home|"
                  r"cheap\w*|discount|lowest price)\b", re.I)
SUPERLATIVE = re.compile(r"\b(#\s?1|number one|best|top[- ]rated|leading|largest|most trusted|fastest)\b", re.I)
INCENTIVE = re.compile(r"\b(gift card|discount|coupon|reward|raffle|drawing|chance to win|in exchange|we'?ll (pay|send) you|"
                       r"bonus|free (gift|dinner|lunch))\b|\$\s?\d", re.I)
GATING = re.compile(r"\b(5[- ]?stars?|five[- ]?stars?|if you (had|have) a (great|good|positive|wonderful)|if you (were|are) "
                    r"(happy|satisfied|pleased)|loved working with us|only if|not happy\?|unhappy\?)\b", re.I)
FAMILY = re.compile(r"\b(your (mom|mother|dad|father|parents?|husband|wife|spouse|son|daughter|kids|children|family|"
                    r"brother|sister|aunt|uncle|grand\w+)|loss|condolence\w*|funeral|passing)\b", re.I)
META_ATTRIBUTE = re.compile(
    r"\b(are you|do you|have you|did you|you'?re|you are|your)\b[^.?!]{0,40}?\b(behind|debt\w*|foreclos\w*|bankrupt\w*|"
    r"divorc\w*|inherit\w*|sick|ill|illness|disab\w*|senior|elderly|retir\w*|credit|broke|struggl\w*|"
    r"can'?t afford|lost your job|unemploy\w*|widow\w*|grief|grieving)\b", re.I)
# A situation word at the start of a sentence speaks to the reader with "you" left out: "Inherited a house?",
# "Facing foreclosure?", "Behind on payments?", "Going through a divorce?" all say the reader is in it.
META_IMPLIED = re.compile(
    r"(^|[.?!]\s+)(inherited|facing|behind on|going through|struggling (with|to)|dealing with|stuck with|"
    r"drowning in|can'?t afford|lost (a|your) (job|loved one)|recently (divorced|widowed|retired))\b", re.I)
YOU_CANT_AFFORD = re.compile(r"\byou\b[^.?!]{0,30}\b(can'?t afford|can'?t keep up|owe|are late)\b", re.I)
HANDLE = re.compile(r"(?<![\w@])@[A-Za-z0-9_.]{3,30}\b")
NAME_SALES = re.compile(r"\b(we buy|cash|sell|selling|fast|offer|offers|houses for cash|home buyers? near)\b", re.I)
PRICE_MARK = re.compile(r"(\$\s?\d|\b\d+\s?%|\bpercent\b|\bdiscount\w*|\blimited time\b)", re.I)
STEER = re.compile(r"\b(stars?|mention|keyword\w*|say (that|how) we|include the words?|name (of )?(our|the) (agent|rep|staff))\b", re.I)
# "Pat S." is fine; "Pat Sample" signs a testimonial with a surname. Two capitalized words after a dash,
# a comma or at the end of a line read as a full name.
PLACE_WORDS = {"county", "city", "township", "valley", "heights", "springs", "hills", "park", "creek", "ridge",
                "station", "village", "beach", "falls", "lake", "mountain", "grove", "point", "tennessee", "tn"}
SURNAME = re.compile(r"(^|[\n,(]\s*|[.!?]\s+|\bby\s+)([A-Z][a-z]+)\s+([A-Z][a-z]{2,})(?=\s*($|[\n,)]|\bof\b|\bin\b))", re.M)
WEAK_CTA = re.compile(r"\b(submit|sign up|learn more|click here|get started|enter)\b", re.I)
EHO = re.compile(r"\bequal housing opportunity\b", re.I)
CONSENT = re.compile(r"\b(consent|agree to receive|by (submitting|clicking)|message (and|&) data rates|reply stop)\b", re.I)
ADDRESS = re.compile(r"\b\d{2,6}\s+[A-Z][a-z]+(\s+[A-Z][a-z]+)*\s+(St|Street|Rd|Road|Ave|Avenue|Dr|Drive|Ln|Lane|Ct|Court|"
                     r"Blvd|Way|Pike|Hwy|Cir|Circle|Pl|Place|Trl|Trail)\b")


def _f(out: list, rule: str, sev: str, msg: str, m: re.Match | str | None = None) -> None:
    matched = m.group(0) if isinstance(m, re.Match) else (m or "")
    out.append(Finding(rule, sev, msg, matched))


INHERIT = re.compile(r"inherit\w*", re.I)
SENTENCE = re.compile(r"[^.?!]+[.?!]*")


def _house_situation_only(t: str) -> bool:
    """True when a Meta line's only list word is a form of "inherit" said about the house ("Selling an inherited
    house in Knox County?"): that names the property's situation, which a person may approve. Any other list word,
    a line that says or implies the reader is in it ("Did you inherit", "Inherited your parents' house?"), or a
    family word in the same sentence keeps it blocked."""
    found = [m.group(0) for m in LIST_WORDS.finditer(t)]
    if not found or not all(INHERIT.fullmatch(w) for w in found):
        return False
    if META_ATTRIBUTE.search(t) or META_IMPLIED.search(t) or YOU_CANT_AFFORD.search(t):
        return False
    return not any(INHERIT.search(s) and FAMILY.search(s) for s in SENTENCE.findall(t))


def _common(text: str, channel: str, out: list) -> None:
    t = text or ""
    if textrules.has_dash(t) or chr(0x2026) in t:
        _f(out, "G-DASH", BLOCK, "an em or en dash, or an ellipsis character")
    if textrules.EMOJI.search(t):
        _f(out, "G-EMOJI", BLOCK, "emoji", textrules.EMOJI.search(t))
    # The equal housing line is required on housing ads and is often printed in capitals
    # ("EQUAL HOUSING OPPORTUNITY"), so it is neither a tell nor shouting.
    plain = EHO.sub("", t)
    tells = textrules.tells(plain)
    if tells:
        _f(out, "G-AIWORDS", BLOCK, "machine-written words", ", ".join(sorted(set(x.lower() for x in tells))[:4]))
    shout = textrules.shouting(plain)
    if shout:
        _f(out, "G-SHOUT", BLOCK, "shouting (all capitals or repeated punctuation)", ", ".join(shout[:3]))
    m = LIST_WORDS.search(t)
    if m:
        if channel in ("meta_ad", "meta_headline") and _house_situation_only(t):
            _f(out, "G-LIST", WARN, "names the house's situation; fine about the property, never the person; a person "
                                    "reads it", m)
        elif channel in OUTBOUND:
            _f(out, "G-LIST", BLOCK, "names a situation or a list in outreach (the seller should feel found, not targeted)", m)
        elif channel in ("gbp_post", "review_reply", "review_request"):
            _f(out, "G-LIST", BLOCK, "names a private situation in public", m)
        else:
            _f(out, "G-LIST", WARN, "names a situation; fine on a page that answers a search, if neutral and never about the reader", m)
    m = MONEY.search(t)
    if m and channel in ("sms", "email", "email_subject", "meta_ad", "meta_headline", "google_ad", "gbp_post",
                         "review_reply", "review_request", "social_post"):
        _f(out, "G-MONEY", BLOCK, "a dollar figure or price signal", m)
    m = PRICE_CLAIM.search(t)
    if m:
        _f(out, "G-PRICECLAIM", BLOCK, "a price claim a cash buyer cannot stand behind", m)
    m = RESCUE.search(t)
    if m:
        _f(out, "G-RESCUE", BLOCK, "offers to stop or delay a foreclosure (foreclosure-rescue laws)", m)
    m = URGENCY.search(t)
    if m:
        _f(out, "G-URGENCY", BLOCK, "manufactured urgency", m)
    m = BOT.search(t)
    if m:
        _f(out, "G-BOT", BLOCK, "claims to be (or not to be) automated; that question goes to a person", m)
    m = FAIR_HOUSING.search(t)
    if m:
        _f(out, "G-FAIRHOUSING", BLOCK if channel in ADS else WARN, "describes who we buy from or a neighborhood by who lives there", m)
    if channel in PUBLIC | {"review_request"} and (ADDRESS.search(t) or textrules.ZIP5.search(t)):
        if channel != "landing_page":
            _f(out, "G-ADDRESS", BLOCK, "a street address or ZIP code in a public or review message",
               ADDRESS.search(t) or textrules.ZIP5.search(t))


def check(text: str, channel: str, *, facts: dict | None = None, extra: dict | None = None) -> list[Finding]:
    """Every finding for one draft on one channel. facts (optional) maps fact names to true values
    (houses_bought, years, reviews, rating, days_to_close) so a number the copy states can be held to
    it. extra carries channel context: headline, cta, fields, in_housing_category, has_cta_button."""
    out: list[Finding] = []
    t = text or ""
    x = extra or {}
    _common(t, channel, out)
    if facts:
        _facts(t, facts, out)
    if channel == "sms":
        if len(t) > LIMITS["sms"]:
            _f(out, "SMS-LEN", BLOCK, "over 320 characters")
        if t.count("?") > 1:
            _f(out, "SMS-QUESTIONS", BLOCK, "more than one question")
        if textrules.URL.search(t):
            _f(out, "SMS-LINK", BLOCK, "a link in a text", textrules.URL.search(t))
        if ";" in t:
            _f(out, "SMS-SEMICOLON", WARN, "a semicolon (nobody texts one)")
    elif channel == "email_subject":
        if len(t) > LIMITS["email_subject"]:
            _f(out, "EMAIL-SUBJECT", BLOCK, "subject over 40 characters")
        m = SPAM.search(t) or re.search(r"\bcash\b", t, re.I)
        if m:
            _f(out, "G-SPAM", BLOCK, "a spam trigger in the subject", m)
        if t[:1].islower():
            _f(out, "EMAIL-CASE", WARN, "subject should start with a capital (sentence case)")
    elif channel == "email":
        links = textrules.URL.findall(t)
        if len(links) != 1:
            _f(out, "EMAIL-LINKS", WARN, "an email should carry exactly one link (has %d)" % len(links))
        m = SPAM.search(t)
        if m:
            _f(out, "G-SPAM", WARN, "a spam trigger word", m)
        if not re.search(r"\bP\.?S\.?\b", t):
            _f(out, "EMAIL-PS", WARN, "no P.S.")
        if x.get("marketing") and not re.search(r"\b(unsubscribe|opt out|stop these)\b", t, re.I):
            _f(out, "EMAIL-CANSPAM", BLOCK, "a marketing email needs an unsubscribe line and a postal address (CAN-SPAM)")
    elif channel in ("meta_ad", "meta_headline"):
        m = META_ATTRIBUTE.search(t) or META_IMPLIED.search(t) or YOU_CANT_AFFORD.search(t)
        if m:
            _f(out, "META-ATTRIBUTE", BLOCK, "asserts or implies the reader's personal attributes (Meta policy)", m)
        if channel == "meta_headline" and len(t) > LIMITS["meta_headline"]:
            _f(out, "META-HEADLINE", WARN, "headline over 40 characters (it truncates)")
        if channel == "meta_ad" and x.get("hook") is not None and len(x["hook"]) > LIMITS["meta_hook"]:
            _f(out, "META-HOOK", WARN, "the hook runs past the first 125 characters (the fold)")
        if x.get("in_housing_category") is False:
            _f(out, "META-SAC", BLOCK, "a seller ad must run in the Housing special ad category")
    elif channel == "google_ad":
        m = SUPERLATIVE.search(t)
        if m and not (facts or {}).get("superlative_source"):
            _f(out, "GOOGLE-SUPERLATIVE", WARN, "a superlative needs a third-party source", m)
        if textrules.PHONE.search(t):
            _f(out, "GOOGLE-PHONE", BLOCK, "a phone number in ad text (use a call asset)", textrules.PHONE.search(t))
    elif channel == "gbp_post":
        if len(t) > LIMITS["gbp_post"]:
            _f(out, "GBP-LEN", BLOCK, "over 1,500 characters")
        if textrules.PHONE.search(t):
            _f(out, "GBP-PHONE", BLOCK, "a phone number in a post (Google rejects them; use the call button)", textrules.PHONE.search(t))
        if textrules.URL.search(t):
            _f(out, "GBP-URL", BLOCK, "a link in the post text (use the button)", textrules.URL.search(t))
        m = textrules.EMAIL.search(t) or HANDLE.search(t)
        if m:
            _f(out, "GBP-CONTACT", BLOCK, "an email or a social handle in the post (Google removes unverified contact details)", m)
        if x.get("has_cta_button") is False:
            _f(out, "GBP-CTA", WARN, "no call-to-action button set")
        m = re.search(r"\d+(\.\d+)?\s?%|\bpercent\b", t, re.I)
        if m:
            # A percentage in a post reads as a claim (of value, of savings) a person has to stand behind.
            _f(out, "GBP-PERCENT", WARN, "a percentage in the post; keep it only if a person can stand behind it", m)
    elif channel == "gbp_name":
        m = NAME_SALES.search(t)
        place = next((p for p in (x.get("places") or []) if p and re.search(r"\b%s\b" % re.escape(p), t, re.I)), "")
        if m or place:
            _f(out, "GBP-NAME", WARN, "the profile name carries %s; the name must be the real business name, "
               "so this is an owner decision with the paperwork ready" % ("a place" if place else "a sales phrase"),
               place or m)
    elif channel == "gbp_description":
        if len(t) > 750:
            _f(out, "GBP-DESC-LEN", WARN, "over about 750 characters")
        for rule, rx, msg in (("GBP-DESC-URL", textrules.URL, "a link"), ("GBP-DESC-PHONE", textrules.PHONE, "a phone number"),
                              ("GBP-DESC-PRICE", PRICE_MARK, "a price, a percentage or a discount")):
            m = rx.search(t)
            if m:
                _f(out, rule, BLOCK, "%s in the description or a custom service (Google rejects it)" % msg, m)
    elif channel == "testimonial":
        for m in SURNAME.finditer(t):
            if m.group(3).lower() in PLACE_WORDS:
                continue                      # "Pat, Knox County" names a place, not a surname
            _f(out, "TESTIMONIAL-SURNAME", BLOCK, "a testimonial signed with a surname (first name and town only)",
               "%s %s" % (m.group(2), m.group(3)))
            break
    elif channel == "review_request":
        n = len(t.split())
        limit = LIMITS["review_request_sms_words"] if x.get("medium", "sms") == "sms" else LIMITS["review_request_email_words"]
        if n > limit:
            _f(out, "REVIEW-REQ-LEN", WARN, "%d words (keep it under %d)" % (n, limit))
        m = INCENTIVE.search(t)
        if m:
            _f(out, "REVIEW-INCENTIVE", BLOCK, "an incentive for a review (Google policy, FTC rule)", m)
        m = GATING.search(t)
        if m:
            _f(out, "REVIEW-GATING", BLOCK, "gates or steers the review", m)
        m = STEER.search(t)
        if m:
            _f(out, "REVIEW-STEER", BLOCK, "asks for stars, keywords or a staff name in the review (Google policy, April 2026)", m)
        if "{link}" not in t and not textrules.URL.search(t):
            _f(out, "REVIEW-LINK", BLOCK, "no review link")
    elif channel == "review_reply":
        n = len(t.split())
        if n > LIMITS["review_reply_words"]:
            _f(out, "REVIEW-REPLY-LEN", WARN, "%d words (keep it under 80)" % n)
        m = FAMILY.search(t)
        if m:
            _f(out, "REVIEW-REPLY-FAMILY", BLOCK, "refers to the seller's family or a loss in public", m)
        if textrules.URL.search(t):
            _f(out, "REVIEW-REPLY-LINK", WARN, "a link in a review reply")
    elif channel == "landing_page":
        _landing(t, x, out)
    elif channel == "video_title":
        if len(t) > 100:
            _f(out, "VIDEO-TITLE", BLOCK, "title over 100 characters")
    return out


def _landing(t: str, x: dict, out: list) -> None:
    h1 = x.get("headline", "")
    if h1 and len(h1.split()) > 14:
        _f(out, "PAGE-H1", WARN, "headline over 14 words")
    if h1 and x.get("market") and x["market"].lower() not in h1.lower():
        _f(out, "PAGE-H1-MARKET", WARN, "headline does not name the market")
    sub = x.get("subhead", "")
    if sub and len(sub.split()) > 30:
        _f(out, "PAGE-SUBHEAD", BLOCK, "subhead over 30 words")
    elif sub and len(sub.split()) > 20:
        _f(out, "PAGE-SUBHEAD", WARN, "subhead over 20 words")
    cta = x.get("cta", "")
    if cta and WEAK_CTA.search(cta):
        _f(out, "PAGE-CTA", WARN, "a weak button label (say what they get: 'Get my offer')", WEAK_CTA.search(cta))
    fields = x.get("required_fields")
    if fields is not None and fields > 4:
        _f(out, "PAGE-FIELDS", WARN, "%d required fields (4 or fewer, address first)" % fields)
    if x.get("has_form") and not CONSENT.search(t):
        _f(out, "PAGE-CONSENT", BLOCK, "a lead form with no consent language near the phone field (TCPA)")
    if not EHO.search(t):
        _f(out, "PAGE-EHO", WARN, "no Equal Housing Opportunity line in the footer")


FACT_RX = {
    "houses_bought": re.compile(r"\b(\d[\d,]*)\+?\s+(houses|homes|properties)\b", re.I),
    "years": re.compile(r"\b(\d+)\+?\s+years\b", re.I),
    "reviews": re.compile(r"\b(\d[\d,]*)\+?\s+(reviews|five-star reviews)\b", re.I),
    "days_to_close": re.compile(r"\bin (?:as few as |as little as )?(\d+)\s+days\b", re.I),
}


def _facts(t: str, facts: dict, out: list) -> None:
    for name, rx in FACT_RX.items():
        for m in rx.finditer(t):
            claimed = int(m.group(1).replace(",", ""))
            true = facts.get(name)
            if true is None:
                _f(out, "G-FACTS", WARN, "states %s with nothing in the facts file to back it" % name.replace("_", " "), m)
            elif name == "days_to_close" and claimed < int(true):
                _f(out, "G-FACTS", BLOCK, "promises a faster close than the facts file allows (%s days)" % true, m)
            elif name != "days_to_close" and claimed > int(true):
                _f(out, "G-FACTS", BLOCK, "claims more than the facts file says (%s)" % true, m)


def blocking(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.severity == BLOCK]


def passes(text: str, channel: str, **kw) -> bool:
    return not blocking(check(text, channel, **kw))


def report(findings: list[Finding]) -> list[str]:
    return [str(f) for f in findings]
