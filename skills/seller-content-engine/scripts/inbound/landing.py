"""The seller landing page: scored on the seller page rubric, or planned from a topic.

Portable: standard library only, no SiftStack imports (the community skills carry this file with
compliance.py, textrules.py and schema_ld.py, which it builds on).

score(html, url="", profile=None, *, ad_text="", pagespeed=None, thank_you="", facts=None) -> dict
    The page against the seller page rubric (100 points): outcome and certainty 15, local proof 15, time
    to close 8, effort removed and simplicity 12, headline and message match 12, what we cover 8, honest
    comparison and risk 8, form and CTA 12, voice and compliance 10. Each dimension is scored only from
    what the page shows: the headline's words and market, the button's label, the form's fields and their
    order, the consent words, the Equal Housing Opportunity line, a click-to-call link, testimonials
    signed with a first name and a town, and the PageSpeed result when one is given. What code cannot
    judge (is every promise true, is every testimonial real and consented) is listed for a person and
    never scored as a pass. Caps: a proof the facts file cannot back caps local proof at 70; a price claim
    or a guarantee caps honest comparison at 60; any compliance BLOCK fails the page whatever the total.
    Gates: under 70 do not ship, 85 or more ships.

brief(topic, profile=None, *, keyword="", url="", facts=None, avatar="") -> dict
    A new page planned: the sections in order, three headline drafts, the form (address first, four
    required fields or fewer, the consent wording beside the phone field for counsel to review, hidden
    fields that keep the ad's click id and the avatar parameter, and the capture snippet when
    inbound/tracking.py is alongside), the FAQ that answers the six questions sellers ask before they
    call, the structured data (schema_ld), and the checks to run before it ships. A fact the profile does
    not hold is a placeholder, never invented. A topic, a URL (a=<id>) or an avatar naming a seller avatar
    (inbound/avatars.py, when alongside) gets that avatar's variant: its headline first, its line under it,
    three lines from the ad's promise, its questions and, for the date avatar, the not-a-lender line.

score_markdown(result) and brief_markdown(result) write either one as a page a person reads.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser

from . import compliance, schema_ld, textrules

RUBRIC = (("outcome", "Outcome and certainty", 15), ("proof", "Local proof", 15), ("time", "Time to close", 8),
          ("effort", "Effort removed and simplicity", 12), ("headline", "Headline and message match", 12),
          ("cover", "What we cover", 8), ("honest", "Honest comparison and risk", 8), ("form", "Form and CTA", 12),
          ("voice", "Voice and compliance", 10))
SHIP, FLOOR = 85, 70

OUTCOME = re.compile(r"\b(cash offer|an offer|fair offer|offer (for|on) your (?:[\w-]+ ){0,3}(house|home|property)|"
                     r"sell your (?:[\w-]+ ){0,3}(house|home|property)|we buy (?:[\w-]+ ){0,3}(houses|homes)|"
                     r"buy your (?:[\w-]+ ){0,3}(house|home|property)|sell (it|the house))\b", re.I)
PLACEHOLDER = re.compile(r"\[(PLACEHOLDER|CONFIRM)[^\]]*\]")
CERTAINTY = re.compile(r"\b(pick (the|your) (closing )?date|on the date you (pick|choose)|closing date you choose|"
                       r"on your timeline|no financing|our own (money|funds|cash)|no (bank|loan) approval|"
                       r"close when you'?re ready|no contingenc\w+|firm (offer|date))\b", re.I)
HERO_NUMBER = re.compile(r"\b\d+\s*(hours?|days?|minutes?|steps?|weeks?)\b", re.I)
TIME_CLAIM = re.compile(r"\b(close|closing|sell|sold)\b[^.?!]{0,40}?\b(\d+\s*(days?|weeks?)|a week|two weeks)\b|"
                        r"\bin (as few as|as little as) \d+ days\b", re.I)
FLEX = re.compile(r"\b(pick (the|your) (closing )?date|on the date you (pick|choose)|on your timeline|"
                  r"close when you'?re ready|on your schedule|whenever you'?re ready)\b", re.I)
EFFORT = (("as-is", re.compile(r"\bas[- ]is\b", re.I)),
          ("no repairs", re.compile(r"\bno (repairs|fixing|fix[- ]ups?)\b|\bwithout (making )?repairs\b", re.I)),
          ("no cleaning", re.compile(r"\bno clean(ing|[- ]?up)\b|\bleave (anything|what you don'?t want|it all|everything) behind\b", re.I)),
          ("no showings", re.compile(r"\bno showings?\b|\bno open houses?\b", re.I)),
          ("no fees or commissions", re.compile(r"\bno (agent )?(fees|commissions?)\b|\bwe pay (the |all )?closing costs\b", re.I)))
COVER = (("closing costs", re.compile(r"\b(we )?pay (all |the usual |the )?closing costs\b", re.I)),
         ("no commission", re.compile(r"\bno (agent |realtor )?commissions?\b", re.I)),
         ("no fees", re.compile(r"\bno (hidden |agent )?fees\b", re.I)),
         ("the paperwork", re.compile(r"\b(we )?handle (all )?(the )?paperwork\b", re.I)),
         ("things left behind", re.compile(r"\bleave (anything|what you don'?t want|it all|everything) behind\b|\bno need to (clean|move)\b", re.I)),
         ("the title work", re.compile(r"\btitle (company|work)\b", re.I)),
         ("moving help", re.compile(r"\bmoving (help|costs?)\b", re.I)))
HONEST = re.compile(r"\b(less than (a |an )?(listing|agent|retail)|usually offers? less|offer less than|"
                    r"below (full )?market|compare (it |us )?(to|with) (a listing|listing|an agent|the market)|"
                    r"list(ing)? (it )?with an agent)\b", re.I)
RISK = re.compile(r"\b(costs? (you )?nothing|you don'?t have to (take|accept) it|take it or leave it|no pressure|"
                  r"say no|no commitment)\b", re.I)
GUARANTEE = re.compile(r"\bguarantee", re.I)
OBJECTIONS = (("Is this a scam?", re.compile(r"\bscam\b|\blegit", re.I)),
              ("How did you get my information?", re.compile(r"how did you (get|find) my|where did you get my", re.I)),
              ("Will you lowball me?", re.compile(r"\blow ?ball|how (do|did) you (come up with|set|figure|get to) (the|your|a) (price|offer|number)", re.I)),
              ("Will you change the price after the walkthrough?", re.compile(r"\bback out\b|\bafter the (walk[- ]?through|inspection)\b|\bchange the (price|offer|number)\b", re.I)),
              ("Do I pay anything?", re.compile(r"\b(do i|will i) (have to )?pay\b|\bcost me\b", re.I)),
              ("Will my neighbors know?", re.compile(r"\bneighbors?\b|\bdiscreet\b|\bno sign\b", re.I)))
STRONG_CTA = re.compile(r"\b(get|see|request) (my|your) (cash |free |fair )?offer\b|\bget my\b", re.I)
REVIEWS = re.compile(r"\b(reviews?|stars?|rated)\b", re.I)
ADDRESS_FIELD = re.compile(r"address|street|property", re.I)
PHONE_FIELD = re.compile(r"phone|mobile|cell|\btel\b", re.I)
HIDDEN_ATTR = re.compile(r"^(utm_|gclid|gbraid|wbraid|fbclid|msclkid|fbc|fbp)", re.I)
STOP = {"the", "and", "for", "your", "you", "our", "with", "that", "this", "from", "are", "was", "will", "have", "what",
        "into", "they", "them", "their", "about", "more", "than", "just", "get"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
SKIP = {"script", "style", "noscript", "template", "svg"}
BLOCK_CLASS = re.compile(r"testimonial|review|quote|customer|story", re.I)
BUTTON_CLASS = re.compile(r"\b(btn|button|cta)\b", re.I)


class _Page(HTMLParser):
    """What a landing page shows, read in one pass: headings, the first line under the headline, every form
    (fields in order, its buttons, its own words), buttons outside forms, links in the menu, testimonial
    blocks, the footer's words, click-to-call links."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.h1, self.h2, self.subhead = "", [], [], ""
        self.text: list[str] = []
        self.footer: list[str] = []
        self.forms: list[dict] = []
        self.buttons: list[str] = []
        self.labels: dict[str, str] = {}
        self.blocks: list[str] = []
        self.nav_links = 0
        self.tel = 0
        self._stack: list[tuple[str, dict | None]] = []
        self._skip = 0
        self._after_h1 = False

    def _in(self, tag: str) -> bool:
        return any(t == tag for t, _c in self._stack)

    def _form(self) -> dict | None:
        for _t, c in reversed(self._stack):
            if c and c.get("kind") == "form":
                return c["form"]
        return None

    def _field(self, tag: str, a: dict) -> None:
        kind = (a.get("type") or ("textarea" if tag == "textarea" else "select" if tag == "select" else "text")).lower()
        form = self._form()
        if kind in ("submit", "button", "image", "reset"):
            label = (a.get("value") or a.get("aria-label") or a.get("alt") or "").strip()
            if label:
                (form["buttons"] if form is not None else self.buttons).append(label)
            return
        f = {"tag": tag, "type": kind, "name": a.get("name", ""), "id": a.get("id", ""),
             "hint": " ".join(a.get(k, "") for k in ("placeholder", "aria-label", "autocomplete")).strip(),
             "required": "required" in a or a.get("aria-required", "").lower() == "true"}
        if form is not None:
            form["fields"].append(f)

    def handle_startendtag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag in ("input", "select", "textarea"):
            self._field(tag, a)

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag in VOID:
            if tag == "input":
                self._field(tag, a)
            return
        cap = None
        cls = a.get("class", "") + " " + a.get("id", "")
        if tag in SKIP:
            self._skip += 1
        elif tag in ("select", "textarea"):
            self._field(tag, a)
        if tag == "title":
            cap = {"kind": "title", "text": []}
        elif tag in ("h1", "h2"):
            cap = {"kind": tag, "text": []}
        elif tag == "p" and self._after_h1 and not self.subhead:
            cap = {"kind": "sub", "text": []}
        elif tag == "form":
            form = {"fields": [], "buttons": [], "text": []}
            self.forms.append(form)
            cap = {"kind": "form", "form": form}
        elif tag == "button":
            cap = {"kind": "button", "text": [], "form": self._form()}
        elif tag == "a":
            href = a.get("href", "").strip().lower()
            if href.startswith("tel:"):
                self.tel += 1
            if self._in("nav"):
                self.nav_links += 1
            if BUTTON_CLASS.search(a.get("class", "")) or a.get("role", "").lower() == "button":
                cap = {"kind": "button", "text": [], "form": self._form()}
        elif tag == "label":
            cap = {"kind": "label", "text": [], "for": a.get("for", "")}
        elif tag == "blockquote" or (tag in ("div", "section", "article", "li", "figure", "p") and BLOCK_CLASS.search(cls)):
            cap = {"kind": "block", "text": []}
        self._stack.append((tag, cap))

    def handle_endtag(self, tag):
        if tag in VOID or not any(t == tag for t, _c in self._stack):
            return
        while self._stack:
            t, cap = self._stack.pop()
            if t in SKIP and self._skip:
                self._skip -= 1
            if cap:
                self._close(cap)
            if t == tag:
                break

    def _close(self, cap: dict) -> None:
        text = re.sub(r"\s+", " ", " ".join(cap.get("text") or [])).strip()
        kind = cap["kind"]
        if kind == "title":
            self.title = text
        elif kind == "h1":
            if text:
                self.h1.append(text)
                self._after_h1 = True
        elif kind == "h2":
            if text:
                self.h2.append(text)
        elif kind == "sub":
            # The line under the headline. A long paragraph there is body copy, not a subhead, and is not
            # held to the subhead's 20 and 30 word rules.
            if len(_words(text)) <= 40:
                self.subhead = text
            self._after_h1 = False
        elif kind == "button" and text:
            (cap["form"]["buttons"] if cap.get("form") is not None else self.buttons).append(text)
        elif kind == "label" and text and cap.get("for"):
            self.labels[cap["for"]] = text
        elif kind == "block" and text:
            self.blocks.append(text)

    def handle_data(self, data):
        if self._skip:
            return
        t = data.strip()
        if not t:
            return
        self.text.append(t)
        if self._in("footer"):
            self.footer.append(t)
        for _tag, cap in self._stack:
            if not cap:
                continue
            if cap["kind"] == "form":
                cap["form"]["text"].append(t)
            elif "text" in cap:
                cap["text"].append(t)


def parse(html: str) -> _Page:
    p = _Page()
    try:
        p.feed(html or "")
        p.close()
    except Exception:  # noqa: BLE001  (a broken page still yields what was read)
        pass
    return p


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9']+(?:-[A-Za-z0-9']+)*", text or "")


CARRIER_WORDS = re.compile(r"\b(reply|text|send)\s+(STOP|HELP|END|QUIT|CANCEL|UNSUBSCRIBE)\b", re.I)


def _probe(text: str) -> str:
    """The page's words as the copy rules should read them. Two lines every compliant page carries would
    otherwise fail it: the Equal Housing Opportunity line (textrules' machine-written list holds the word
    "opportunity") and a carrier keyword in the consent words ("Reply STOP" reads as shouting). The EHO
    line is checked on the page's own words instead (signals: eho)."""
    t = compliance.EHO.sub("Equal Housing line", text or "")
    t = PLACEHOLDER.sub("", t)            # a brief's markers are replaced with facts before anything ships
    return CARRIER_WORDS.sub(lambda m: "%s %s" % (m.group(1), m.group(2).lower()), t)


def _places(profile: dict | None) -> list[str]:
    area = (profile or {}).get("service_area") or {}
    out = []
    for c in area.get("counties") or []:
        if c:
            out.append(str(c) if str(c).lower().endswith("county") else "%s County" % c)
            out.append(str(c))
    out += [str(x) for x in list(area.get("cities") or []) + list(area.get("neighborhoods") or []) if x]
    seen, keep = set(), []
    for x in out:
        if x.lower() not in seen:
            seen.add(x.lower())
            keep.append(x)
    return keep


def _named(text: str, places: list[str]) -> list[str]:
    low = (text or "").lower()
    return [p for p in places if re.search(r"\b%s\b" % re.escape(p.lower()), low)]


def _signatures(blocks: list[str], places: list[str]) -> list[str]:
    """Testimonials signed with a first name and a town ("Pat, Maryville", "Pat S. of Alcoa")."""
    town = "|".join(re.escape(p) for p in sorted(places, key=len, reverse=True)) if places \
        else r"[A-Z][a-z]+(?:\s[A-Z][a-z]+)?"
    rx = re.compile(r"\b([A-Z][a-z]{1,15})(?:\s+[A-Z]\.)?\s*(?:,|\bof\b|\bin\b|\bfrom\b|\()\s*(%s)\b" % town)
    out = []
    for b in blocks:
        for m in rx.finditer(b):
            sig = "%s, %s" % (m.group(1), m.group(2))
            if sig not in out:
                out.append(sig)
    return out


def _label_of(f: dict, labels: dict) -> str:
    """Everything that names a field, joined, for matching (its label, its name, its placeholder)."""
    return " ".join(x for x in (labels.get(f.get("id", ""), ""), f.get("name", ""), f.get("hint", "")) if x)


def _shown(f: dict, labels: dict) -> str:
    """The one name a person would read for a field."""
    return labels.get(f.get("id", ""), "") or f.get("hint", "") or f.get("name", "") or f.get("type", "")


def signals(html: str, profile: dict | None = None) -> dict:
    """Everything the scorer reads from a page, for a person to check too."""
    p = parse(html)
    text = re.sub(r"\s+", " ", " ".join(p.text)).strip()
    form = max(p.forms, key=lambda f: len([x for x in f["fields"] if x["type"] != "hidden"]), default=None)
    fields = [f for f in (form or {}).get("fields", []) if f["type"] != "hidden"]
    hidden = [f for f in (form or {}).get("fields", []) if f["type"] == "hidden"]
    marked = [f for f in fields if f["required"]]
    required = len(marked) if marked else len(fields)
    first = fields[0] if fields else None
    places = _places(profile)
    nodes, ld_errors = schema_ld.extract(html or "")
    headline = p.h1[0] if p.h1 else ""
    cta = ((form or {}).get("buttons") or [""])[0] or (p.buttons[0] if p.buttons else "")
    return {"title": p.title, "headline": headline, "h1_count": len(p.h1), "subhead": p.subhead or (p.h2[0] if p.h2 else ""),
            "text": text, "lead_text": " ".join(_words(text)[:60]), "footer": " ".join(p.footer),
            "has_form": bool(form), "fields": [_shown(f, p.labels) for f in fields],
            "required_fields": required, "required_marked": bool(marked),
            "address_first": bool(first and ADDRESS_FIELD.search(_label_of(first, p.labels))),
            "phone_field": any(f["type"] == "tel" or PHONE_FIELD.search(_label_of(f, p.labels)) for f in fields),
            "form_text": " ".join((form or {}).get("text") or []),
            "hidden_attribution": sorted({f["name"] for f in hidden if HIDDEN_ATTR.search(f.get("name") or "")}),
            "cta": cta, "buttons": list(((form or {}).get("buttons") or [])) + p.buttons,
            "tel_links": p.tel, "nav_links": p.nav_links, "blocks": p.blocks,
            "testimonials": _signatures(p.blocks or [text], places), "places_named": _named(text, places),
            "headline_places": _named(headline, places), "places": places,
            "schema_types": schema_ld.types_of(nodes), "schema_problems": ld_errors + (schema_ld.check(nodes, profile) if nodes else []),
            "eho": bool(compliance.EHO.search(text))}


def _speed(pagespeed: dict | None) -> tuple:
    """(fraction of the 0.2 speed share, found, fix, person) from a pagespeed.digest result."""
    if not pagespeed:
        return 0.1, "", "", "Run PageSpeed on the page (mobile): a slow page on a phone loses sellers before the form."
    if pagespeed.get("error"):
        return 0.1, "", "", "PageSpeed did not answer (%s); run it again on the page (mobile)." % str(pagespeed["error"])[:80]
    perf = (pagespeed.get("scores") or {}).get("performance")
    lcp = ((pagespeed.get("field") or {}).get("LCP") or {}).get("verdict", "")
    if (perf is not None and perf < 50) or lcp == "poor":
        what = "mobile performance %s of 100" % perf if perf is not None else "real visitors wait too long for the page"
        return 0.0, "", "Make the page fast on a phone (%s); a slow page costs sellers before they see the form." % what, ""
    if lcp == "needs improvement":
        return 0.1, "mobile speed is middling (largest paint needs improvement)", \
            "Speed up the page's largest picture or headline on a phone (largest paint needs improvement).", ""
    return 0.2, "fast on a phone (mobile performance %s)" % (perf if perf is not None else "good"), "", ""


def _dims(s: dict, facts: dict | None, ad_text: str, pagespeed: dict | None, thank_you: str) -> dict:
    """Each dimension's (fraction 0 to 1, found, fixes, for a person)."""
    text, h1, sub = s["text"], s["headline"], s["subhead"]
    hero = " ".join((h1, sub, s["lead_text"]))
    d = {}

    f, found, fixes, person = 0.0, [], [], []
    m = OUTCOME.search(hero)
    if m:
        f += 0.4
        found.append("the outcome is named up top (%s)" % m.group(0))
    else:
        fixes.append("Name the outcome in the headline or the line under it: a cash offer for the house, sold on the seller's date.")
    m = CERTAINTY.search(text)
    if m:
        f += 0.35
        found.append("it says what makes the sale certain (%s)" % m.group(0))
    else:
        fixes.append("Say what makes the sale certain: the company's own money, no bank approval, the closing date the seller picks.")
    if HERO_NUMBER.search(hero):
        f += 0.25
        found.append("a number about time or process sits up top")
    else:
        fixes.append("Put one true number about time or process near the top (for example three steps, or how soon you call back).")
    d["outcome"] = (f, found, fixes, person)

    f, found, fixes, person = 0.0, [], [], []
    sigs = s["testimonials"]
    if len(sigs) >= 2:
        f += 0.45
        found.append("%d testimonials signed with a first name and a town" % len(sigs))
    elif sigs:
        f += 0.25
        found.append("one testimonial signed with a first name and a town")
        fixes.append("Add a second testimonial signed with a first name and a town (written consent on file).")
    else:
        fixes.append("Add two or more testimonials signed with a first name and a town (written consent on file).")
    count = compliance.FACT_RX["houses_bought"].search(text)
    if count:
        f += 0.2
        found.append("a count of houses bought (%s)" % count.group(0))
    else:
        fixes.append("State how many houses the company has bought, from the facts file.")
    if REVIEWS.search(text):
        f += 0.15
        found.append("reviews are shown or named")
    else:
        fixes.append("Show the real review count and rating, or embed the reviews.")
    n = len(s["places_named"])
    if n >= 2:
        f += 0.2
        found.append("names the places it buys in (%s)" % ", ".join(s["places_named"][:4]))
    elif n == 1:
        f += 0.1
        fixes.append("Name more of the towns and counties you buy in.")
    elif s["places"]:
        fixes.append("Name the towns and counties you buy in.")
    else:
        f += 0.1
        person.append("The profile names no service area, so the places on the page were not checked.")
    capped = False
    if count and not (facts or {}).get("houses_bought"):
        capped = True
        person.append("The count of houses on the page is not in the facts file; local proof is capped at 70 until it is.")
    if sigs:
        person.append("Each testimonial is real, from a seller who agreed in writing, and on file.")
    d["proof"] = (min(f, 0.7) if capped else f, found, fixes, person)

    f, found, fixes, person = 0.0, [], [], []
    m = TIME_CLAIM.search(text)
    if m:
        f += 0.6
        found.append("states a time to close (%s)" % m.group(0))
        person.append("The close time stated is one the company keeps on most deals.")
    else:
        fixes.append("Say how soon the company can close, as a true number.")
    m = FLEX.search(text)
    if m:
        f += 0.4
        found.append("the seller picks the date (%s)" % m.group(0))
    else:
        fixes.append("Say the seller picks the closing date.")
    d["time"] = (f, found, fixes, person)

    f, found, fixes, person = 0.0, [], [], []
    hits = [name for name, rx in EFFORT if rx.search(text)]
    f += 0.12 * len(hits)
    if hits:
        found.append("work removed: %s" % ", ".join(hits))
    if len(hits) < 3:
        fixes.append("Say what the seller does not have to do: no repairs, no cleaning, no showings, no commissions.")
    if s["nav_links"] <= 3:
        f += 0.2
        found.append("one path: %s" % ("no menu" if not s["nav_links"] else "a short menu (%d links)" % s["nav_links"]))
    else:
        fixes.append("Take the menu off the page or keep it to three links, so the form is the one path (%d menu links now)." % s["nav_links"])
    sp, spf, spx, spp = _speed(pagespeed)
    f += sp
    if spf:
        found.append(spf)
    if spx:
        fixes.append(spx)
    if spp:
        person.append(spp)
    d["effort"] = (min(f, 1.0), found, fixes, person)

    f, found, fixes, person = 0.0, [], [], []
    if not h1:
        fixes.append("Give the page one H1 headline.")
    else:
        n = len(_words(h1))
        if n <= 14:
            f += 0.3
            found.append("the headline is %d words" % n)
        else:
            fixes.append("Cut the headline to 14 words or fewer (%d now)." % n)
        if s["headline_places"]:
            f += 0.3
            found.append("the headline names the market (%s)" % s["headline_places"][0])
        elif s["places"]:
            fixes.append("Name the market in the headline (the county or the city).")
        else:
            f += 0.15
            person.append("The profile names no service area, so the market in the headline was not checked.")
        if OUTCOME.search(h1):
            f += 0.2
            found.append("the headline names the outcome")
        else:
            fixes.append("Name the outcome in the headline (a cash offer, sold as-is).")
    if ad_text.strip():
        want = {w.lower() for w in _words(ad_text) if len(w) > 3 and w.lower() not in STOP}
        have = {w.lower() for w in _words(h1 + " " + sub)}
        share = len(want & have) / len(want) if want else 0.0
        if share >= 0.5:
            f += 0.2
            found.append("the headline echoes the ad (%d%% of its words)" % round(100 * share))
        elif share >= 0.25:
            f += 0.1
            fixes.append("Echo more of the ad's own words in the headline (%d%% match now)." % round(100 * share))
        else:
            fixes.append("Echo the ad's words in the headline, so the click lands on what the ad promised.")
    else:
        f += 0.1
        person.append("Check the headline against the ad or search that sends the traffic (message match).")
    if s["h1_count"] > 1:
        fixes.append("Keep one H1 on the page (%d now)." % s["h1_count"])
    d["headline"] = (min(f, 1.0), found, fixes, person)

    f, found, fixes, person = 0.0, [], [], []
    items = [name for name, rx in COVER if rx.search(text)]
    f = {0: 0.0, 1: 0.4, 2: 0.7}.get(len(items), 1.0)
    if items:
        found.append("covers: %s" % ", ".join(items))
        person.append("Every item listed as covered is true; one that is not caps this at 60.")
    if len(items) < 3:
        fixes.append("List what the company covers, only items it truly covers (the usual closing costs, the paperwork, anything left behind).")
    d["cover"] = (f, found, fixes, person)

    f, found, fixes, person = 0.0, [], [], []
    m = HONEST.search(text)
    if m:
        f += 0.5
        found.append("an honest comparison with listing (%s)" % m.group(0))
    else:
        fixes.append("Add the honest comparison: investors usually offer less than a listing might bring, and in return the seller gets speed, a firm date and no repairs.")
    m = RISK.search(text)
    if m:
        f += 0.5
        found.append("the risk is taken away (%s)" % m.group(0))
    else:
        fixes.append("Say that getting an offer costs nothing and the seller does not have to take it.")
    claim = compliance.PRICE_CLAIM.search(text) or GUARANTEE.search(text)
    if claim:
        f = min(f, 0.6)
        fixes.append("Take out the price claim or guarantee (%s): it caps this at 60." % claim.group(0))
    d["honest"] = (f, found, fixes, person)

    f, found, fixes, person = 0.0, [], [], []
    if not s["has_form"]:
        fixes.append("Put a short form on the page: the property address first, then the first name and phone.")
    else:
        if s["address_first"]:
            f += 0.25
            found.append("the property address is the first field")
        else:
            fixes.append("Ask for the property address first (it is the easiest question and the one that matters).")
        if s["required_fields"] <= 4:
            f += 0.2
            found.append("%d required fields" % s["required_fields"])
        else:
            fixes.append("Cut the form to four required fields or fewer (%d now)." % s["required_fields"])
        if not s["required_marked"] and s["fields"]:
            person.append("No field is marked required, so every visible field was counted.")
        cta = s["cta"]
        if cta and STRONG_CTA.search(cta):
            f += 0.25
            found.append('the button says what they get ("%s")' % cta[:40])
        elif cta and compliance.WEAK_CTA.search(cta):
            fixes.append('Change the button from "%s" to what they get: "Get my offer".' % cta[:40])
        else:
            f += 0.12 if cta else 0.0
            fixes.append('Label the button with what they get, in their words: "Get my offer".')
        if s["phone_field"]:
            if compliance.CONSENT.search(s["form_text"]) or compliance.CONSENT.search(text):
                f += 0.2
                found.append("consent words sit with the form")
            else:
                fixes.append("Put the consent words beside the phone field (reviewed by counsel) before any call or text.")
        else:
            f += 0.2
            person.append("The form asks for no phone number, so no consent words were needed; a call needs a number.")
        if s["tel_links"]:
            f += 0.1
            found.append("a click-to-call link")
        else:
            fixes.append("Add a click-to-call link for sellers who would rather phone.")
        if thank_you.strip():
            if re.search(r"\b(within|in the next|by)\b[^.]{0,30}\b(minutes?|hours?|today|tomorrow)\b", thank_you, re.I):
                found.append("the thank-you page says when they hear back")
            else:
                fixes.append("Make the thank-you page say exactly what happens next and when (who calls, and how soon).")
        else:
            person.append("The thank-you page says exactly what happens next (who calls, how soon, what they will ask).")
    d["form"] = (min(f, 1.0), found, fixes, person)
    return d


def score(html: str, url: str = "", profile: dict | None = None, *, ad_text: str = "", pagespeed: dict | None = None,
          thank_you: str = "", facts: dict | None = None) -> dict:
    """The page on the seller rubric: total, verdict, each dimension with what was found and what to fix,
    the compliance findings, the questions sellers ask that the page leaves open, and the fixes in order."""
    s = signals(html, profile)
    d = _dims(s, facts, ad_text or "", pagespeed, thank_you or "")
    market = (s["headline_places"] or s["places_named"] or [""])[0]
    findings = compliance.check(_probe(s["text"]), "landing_page", facts=facts,
                                extra={"headline": _probe(s["headline"]), "subhead": _probe(s["subhead"]), "cta": s["cta"],
                                       "required_fields": s["required_fields"] if s["has_form"] else None,
                                       "has_form": s["has_form"], "market": market})
    if s["eho"]:
        findings = [x for x in findings if x.rule != "PAGE-EHO"]
    for b in s["blocks"]:
        findings += [x for x in compliance.check(b, "testimonial") if x.rule == "TESTIMONIAL-SURNAME"]
    blocks = compliance.blocking(findings)
    warns = [x for x in findings if x.severity != compliance.BLOCK]
    if blocks:
        vf = 0.0
    else:
        vf = 1.0 - sum(0.3 if x.rule == "PAGE-EHO" else 0.1 for x in warns)
    d["voice"] = (max(0.0, vf), ["no compliance block"] if not blocks else [],
                  [str(x) for x in blocks] + [str(x) for x in warns], [])
    dims, total = [], 0.0
    for key, label, pts in RUBRIC:
        f, found, fixes, person = d[key]
        got = round(max(0.0, min(1.0, f)) * pts, 1)
        total += got
        dims.append({"key": key, "label": label, "points": got, "max": pts, "found": found, "fixes": fixes, "person": person})
    total = int(round(total))
    open_q = [q for q, rx in OBJECTIONS if not rx.search(s["text"])]
    if blocks:
        verdict = "fails: a compliance block must come out first"
    elif total < FLOOR:
        verdict = "do not ship yet (under %d)" % FLOOR
    elif total < SHIP:
        verdict = "fix, then ship (%d to %d)" % (FLOOR, SHIP - 1)
    else:
        verdict = "ready to ship (%d or more)" % SHIP
    order = sorted(dims, key=lambda x: -(x["max"] - x["points"]))
    fixes = ["Voice and compliance: %s" % str(x) for x in blocks]
    for x in order:
        for fx in x["fixes"]:
            line = "%s (%s of %d): %s" % (x["label"], ("%g" % x["points"]), x["max"], fx)
            if x["key"] == "voice" and any(fx == str(b) for b in blocks):
                continue
            fixes.append(line)
    if PLACEHOLDER.search(s["text"]):
        fixes.insert(0, "The live page still shows [PLACEHOLDER] or [CONFIRM] markers: replace each with a true fact.")
    if open_q:
        fixes.append("Answer on the page what sellers ask before they call: %s" % "; ".join(open_q))
    if s["has_form"] and not s["hidden_attribution"]:
        fixes.append("Keep the ad's click id and UTM tags in hidden form fields (gclid, fbclid, utm_source, utm_medium, "
                     "utm_campaign), so every lead is credited to the channel that paid for it.")
    if not s["schema_types"]:
        fixes.append("Add the business's structured data (LocalBusiness) and the page's Service and FAQ markup.")
    for p in s["schema_problems"]:
        fixes.append("Structured data: %s." % p)
    person = [p for x in dims for p in x["person"]]
    return {"url": url, "total": total, "verdict": verdict, "failed": bool(blocks), "dimensions": dims,
            "compliance": [str(x) for x in findings], "open_questions": open_q, "fixes": fixes, "person": person,
            "signals": {k: v for k, v in s.items() if k not in ("text", "blocks", "form_text", "lead_text", "places")}}


# ---------------------------------------------------------------------- a new page
TOPIC_COUNTY = re.compile(r"\b(?!(?:in|of|the|a|an|near|around)\b)([a-z][\w'-]*)\s+county\b", re.I)
TOPIC_PLACE = re.compile(r"\b(?:in|around|near)\s+([A-Z][\w'-]*(?:\s+[A-Z][\w'-]*){0,2})\s*$")


def _market(topic: str, profile: dict | None) -> str:
    places = _places(profile)
    for p in sorted(places, key=len, reverse=True):
        m = re.search(r"\b%s(\s+county)?\b" % re.escape(p), topic or "", re.I)
        if m:
            return m.group(0).strip().title() if m.group(0).islower() else m.group(0).strip()
    m = TOPIC_COUNTY.search(topic or "")          # a place the topic names, when the profile names none
    if m:
        return "%s County" % m.group(1).capitalize()
    m = TOPIC_PLACE.search((topic or "").strip())
    if m:
        return m.group(1)
    area = (profile or {}).get("service_area") or {}
    if area.get("counties"):
        c = str(area["counties"][0])
        return c if c.lower().endswith("county") else "%s County" % c
    if area.get("cities"):
        return str(area["cities"][0])
    return ""


def _situation(topic: str, market: str) -> str:
    t = " ".join((topic or "").split())
    if market:
        t = re.sub(r"\b(in|around|near)\s+%s\b" % re.escape(market), "", t, flags=re.I)
        t = re.sub(re.escape(market), "", t, flags=re.I)
    t = re.sub(r"\b(a page (for|about)|landing page|page)\b", "", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" ,.:").lower()
    return t


def _fact(facts: dict | None, key: str, said: str, placeholder: str) -> str:
    v = (facts or {}).get(key)
    return said % v if v not in (None, "") else placeholder


def _drafts(situation: str, market: str) -> list[str]:
    place = market or "[PLACEHOLDER: county or city]"
    out = ["Sell your %s house as-is, on the date you pick" % place,
           "A cash offer for your %s house, with no repairs or showings" % place]
    if situation.startswith("sell ") and len(situation.split()) > 2:
        out.append("Selling %s in %s: a cash offer and no repairs" % (situation[5:], place))
    else:
        out.append("We buy %s houses in any condition, on your timeline" % place)
    return [textrules.sentence_case(textrules.clean(h)) for h in out]


ROUND1_HIDDEN = ["gclid", "gbraid", "wbraid", "fbclid", "msclkid", "utm_source", "utm_medium", "utm_campaign",
                 "utm_term", "utm_content", "a", "landing_url", "referrer"]
A_PARAM = re.compile(r"(?:^|[?&\s])a=([a-z]+)\b", re.I)


def avatar_for_page(topic: str = "", url: str = "", avatar: str = "") -> str:
    """The seller avatar a page is for: the one named outright, the a=<id> in the URL or the topic, or one the
    topic names in words ("sell an inherited house in Knox County"); "" for a general page."""
    try:
        from . import avatars
    except ImportError:
        return ""
    for value in (avatar, (A_PARAM.search(url or "") or [None, ""])[1], (A_PARAM.search(topic or "") or [None, ""])[1]):
        key = str(value or "").strip().lower()
        if key in avatars.AVATARS:
            return key
    return avatars.match_angle(topic) or ""


def _head_key(headline: str) -> str:
    """A headline reduced to its words, so "as it is" and "as-is" read as the same draft."""
    t = re.sub(r"\bas it is\b", "as is", str(headline or "").lower())
    return " ".join(re.findall(r"[a-z0-9]+", t))


def capture(profile: dict | None) -> tuple[list[str], str]:
    """(hidden fields, the capture snippet): the tracking module's when it is alongside (inbound/tracking.py
    keeps the click ids, the UTM tags and the avatar parameter in first-party storage and fills every form),
    else round 1's hidden-field list and no snippet."""
    ads = (profile or {}).get("ads") or {}
    try:
        from . import tracking
    except ImportError:
        return list(ROUND1_HIDDEN), ""
    hidden = list(dict.fromkeys(list(getattr(tracking, "HIDDEN_FIELDS", []) or []) + ROUND1_HIDDEN))
    try:
        snippet = tracking.capture_snippet(pixel_id=str(ads.get("meta_pixel_id") or ""),
                                           google_tag_id=str(ads.get("google_tag_id") or ""))
    except Exception:  # noqa: BLE001  (a snippet that cannot be built leaves the page plan whole, with the list)
        snippet = ""
    return hidden, snippet or ""


def brief(topic: str, profile: dict | None = None, *, keyword: str = "", url: str = "", facts: dict | None = None,
          avatar: str = "") -> dict:
    """A new seller page planned from a topic ("sell an inherited house in Knox County"). A topic, a URL or an
    avatar that names a seller avatar (inbound/avatars.py, or a=<id>) gets that avatar's page: its headline,
    the line under it, three short lines from the ad's promise and its questions, so the page says what the ad's
    first line said."""
    p = profile or {}
    b = p.get("business") or {}
    market = _market(topic, p)
    place = market or "[PLACEHOLDER: county or city]"
    situation = _situation(topic, market) or "sell a house as-is"
    name = b.get("name") or "[PLACEHOLDER: business name]"
    phone = b.get("phone") or "[PLACEHOLDER: business phone]"
    aid = avatar_for_page(topic, url, avatar)
    variant, callout = {}, ""
    if aid:
        from . import avatars
        variant = avatars.landing(aid, p, area=market)
        callout = avatars.callout(aid, market or "your area")[0]
    heads = []
    drafts = _drafts(situation, market)
    if variant:
        drafts = [variant["headline"]] + [h for h in drafts if _head_key(h) != _head_key(variant["headline"])][:2]
    for h in drafts:
        f = [x for x in compliance.check(_probe(h), "landing_page", extra={"headline": h, "market": market})
             if x.rule != "PAGE-EHO"]          # a headline alone has no footer
        heads.append({"text": h, "words": len(_words(h)), "findings": [str(x) for x in f]})
    subhead = "We buy %s houses as-is. Tell us about yours for a cash offer you can take or leave." % place
    if len(_words(subhead)) > 20:
        subhead = "We buy houses as-is, for a cash offer you can take or leave."
    if variant:
        subhead = variant["subhead"]
    houses = _fact(facts, "houses_bought", "%s houses bought", "[PLACEHOLDER: true count of houses bought, from the facts file]")
    reviews = _fact(facts, "reviews", "%s reviews", "[PLACEHOLDER: real review count and rating]")
    consent = ("By clicking Get my offer, I agree that %s may call and text me about my property at the number I "
               "entered, including with automated technology. Consent is not a condition of any sale. Message and "
               "data rates may apply. Reply stop to opt out." % name)
    hidden, snippet = capture(p)
    form = {"fields": [{"label": "Property address", "required": True, "note": "first, with address autocomplete"},
                       {"label": "First name", "required": True, "note": ""},
                       {"label": "Phone", "required": True, "note": "the consent words sit right beside this field"},
                       {"label": "Email", "required": False, "note": "optional"}],
            "button": "Get my offer",
            "consent": consent,
            "hidden": hidden,
            "snippet": snippet,
            "thank_you": ("Thanks. [PLACEHOLDER: who] will call you within [PLACEHOLDER: how many minutes] to ask a few "
                          "questions about the house."),
            "counsel": "Have counsel review the consent words before the form goes live."}
    faq = [(f["q"], f["a"]) for f in (variant.get("faq") or [])]
    faq += [("Is this a scam?",
            "No. %s is a local company that buys houses in %s. Look us up, read what past sellers said, and meet us "
            "at the house before you sign anything." % (name, place)),
           ("How did you get my information?",
            "You found us. We only use what you type in the form to talk with you about your house."),
           ("Will you lowball me?",
            "We're investors, so we usually offer less than a listing might bring. We show you how we got to the "
            "number, and you're free to say no."),
           ("Will you change the price after the walkthrough?",
            "We tell you what could change the number before we walk the house. [CONFIRM: how the company handles "
            "this]"),
           ("Do I pay anything?",
            "Getting an offer costs nothing. [CONFIRM: who pays the closing costs and any fees]"),
           ("Will my neighbors know?",
            "We don't put a sign in the yard or list the house, and we keep what you tell us private. [CONFIRM]")]
    low = (topic or "").lower()

    def asked(word: str) -> bool:
        return any(word in q.lower() for q, _a in faq)

    if re.search(r"inherit|probate|estate|executor", low) and not asked("probate"):
        faq.append(("Can the house be sold before probate is finished?",
                    "Often an estate can sell during probate with the executor's or the court's approval. A probate "
                    "lawyer can tell you what applies to yours."))
    if re.search(r"repair|condition|fixer|as[- ]is|damage", low) and not asked("fix anything"):
        faq.append(("Do I need to fix anything first?",
                    "No. We buy houses as-is, so there is nothing to fix or clean before you sell."))
    if re.search(r"tenant|rental|landlord", low) and not asked("tenant"):
        faq.append(("Can you buy it with tenants in place?", "[CONFIRM] Yes, we buy rentals with the tenants in place."))
    if not asked("how fast"):
        faq.append(("How fast can you close?", "You pick the closing date. [CONFIRM: the company's usual close time]"))
    comparison = ("We're investors, so we usually offer less than a listing might bring. In return you get a firm date, "
                  "no repairs and no showings. Getting an offer costs nothing, and you don't have to take it.")
    steps = ["Tell us about the house.", "We call you, ask a few questions and make a cash offer.",
             "If it works for you, you pick the closing date."]
    bullets = list(variant.get("bullets") or [])
    sections = [
        {"name": "Hero", "what": ("the H1, the line under it, %sthe form beside it, and one proof line under the button"
                                  % ("three short lines from the ad's promise, " if bullets else "")),
         "copy": [heads[0]["text"], subhead] + bullets + ["%s. %s." % (houses, reviews)]},
        {"name": "How it works", "what": "three plain steps", "copy": steps},
        {"name": "What we cover", "what": "only what the company truly covers",
         "copy": ["[CONFIRM] We pay the usual closing costs.", "[CONFIRM] No agent commission.",
                  "[CONFIRM] Leave behind anything you don't want."]},
        {"name": "Honest comparison", "what": "investors offer less; the seller gets speed and certainty",
         "copy": [comparison]},
        {"name": "Proof", "what": "testimonials signed with a first name and a town, written consent on file",
         "copy": ["[PLACEHOLDER: a real testimonial], Pat, %s" % place, houses, reviews]},
        {"name": "FAQ", "what": "the questions sellers ask before they call", "copy": [q for q, _a in faq]},
        {"name": "Final call to action", "what": "the button again, and the phone as a click-to-call link",
         "copy": ["Get my offer", "Or call %s" % phone]},
        {"name": "Footer", "what": "the business name, the Equal Housing Opportunity line, privacy and consent%s"
                                   % (", and what the company is not" if variant.get("disclaimer") else ""),
         "copy": ["%s. Equal Housing Opportunity." % name] + ([variant["disclaimer"]] if variant.get("disclaimer") else [])},
    ]
    page_text = " ".join([heads[0]["text"], subhead] + bullets + steps + [comparison, consent] + [a for _q, a in faq]
                         + ["%s. Equal Housing Opportunity." % name] + ([variant["disclaimer"]] if variant.get("disclaimer") else []))
    findings = [x for x in compliance.check(_probe(page_text), "landing_page", facts=facts,
                                            extra={"headline": heads[0]["text"], "subhead": subhead, "cta": form["button"],
                                                   "required_fields": 3, "has_form": True, "market": market})
                if x.rule != "PAGE-EHO"]      # the footer carries the line (checked on the page's own words)
    service_url = url or ((b.get("site") or "").rstrip("/") + "/" + _slug(topic) if b.get("site") else "")
    nodes = []
    if b.get("name"):
        nodes.append(schema_ld.business(p))
    nodes.append(schema_ld.service(p, textrules.sentence_case(situation), subhead, service_url,
                                   [market] if market else None))
    nodes.append(schema_ld.faq(faq))
    placeholders = len(re.findall(r"\[(PLACEHOLDER|CONFIRM)[^\]]*\]", page_text + " " + " ".join(
        x for s in sections for x in s["copy"]) + " " + form["thank_you"]))
    checks = ["Replace every [PLACEHOLDER] and [CONFIRM] with a true fact, in the page and the markup together "
              "(%d now)." % placeholders,
              "Counsel reviews the consent words beside the phone field.",
              "The form keeps the click id, the UTM tags and the avatar parameter in hidden fields, and posts to the "
              "inbound hook%s." % (" (the capture snippet below fills them on every form)" if snippet else ""),
              "The face in the ad is the face on the page.",
              ("The page says the same thing the ad's first line says (\"%s\")." % callout) if callout else
              "The page says the same thing the ad's first line says.",
              "PageSpeed on the live page (mobile): performance 50 or more, largest paint good.",
              "Score the live page with landing_brief: 85 or more ships, under 70 does not."]
    if aid:
        checks.insert(4, "Ads for this seller link here with a=%s, so this variant is the one they see." % aid)
    if keyword:
        checks.append('The headline echoes the search "%s" (message match).' % keyword)
    return {"topic": topic, "market": market, "situation": situation, "headlines": heads, "subhead": subhead,
            "avatar": aid, "callout": callout, "bullets": bullets, "disclaimer": variant.get("disclaimer") or "",
            "sections": sections, "form": form, "faq": faq, "schema": nodes, "schema_tag": schema_ld.script_tag(nodes),
            "url": service_url, "checks": checks, "placeholders": placeholders,
            "findings": [str(x) for x in findings], "blocks": [str(x) for x in compliance.blocking(findings)]}


def _slug(text: str) -> str:
    return "-".join(_words((text or "").lower()))[:80] or "page"


def score_markdown(r: dict) -> str:
    lines = ["# Landing page score: %s" % (r.get("url") or "the page"), "",
             "**%d of 100: %s**" % (r["total"], r["verdict"]), "", "| Dimension | Points | Found |", "|---|---|---|"]
    for d in r["dimensions"]:
        lines.append("| %s | %s of %d | %s |" % (d["label"], ("%g" % d["points"]), d["max"],
                                               "; ".join(d["found"]).replace("|", "/") or "nothing yet"))
    lines += ["", "## Fixes, biggest first", ""] + ["%d. %s" % (i, f) for i, f in enumerate(r["fixes"], 1)]
    if r.get("person"):
        lines += ["", "## For a person to check", ""] + ["- %s" % p for p in r["person"]]
    if r.get("compliance"):
        lines += ["", "## Compliance findings", ""] + ["- %s" % c for c in r["compliance"]]
    return "\n".join(lines) + "\n"


def brief_markdown(b: dict) -> str:
    lines = ["# Landing page brief: %s" % b["topic"], "", "Market: %s" % (b["market"] or "not set in the profile"), ""]
    if b.get("avatar"):
        lines += ["Seller avatar: %s (ads link here with a=%s). The ad's first line: \"%s\"" % (
            b["avatar"], b["avatar"], b.get("callout", "")), ""]
    lines += ["## Headline drafts (pick one, keep two as tests)", ""]
    lines += ["- %s (%d words)" % (h["text"], h["words"]) for h in b["headlines"]]
    lines += ["", "Line under it: %s" % b["subhead"], "", "## Sections, in order", ""]
    for i, s in enumerate(b["sections"], 1):
        lines.append("%d. **%s**: %s" % (i, s["name"], s["what"]))
        lines += ["   - %s" % c for c in s["copy"]]
    f = b["form"]
    lines += ["", "## The form", ""]
    lines += ["- %s (%s)%s" % (x["label"], "required" if x["required"] else "optional",
                               (": " + x["note"]) if x["note"] else "") for x in f["fields"]]
    lines += ["- Button: %s" % f["button"], "- Hidden fields: %s" % ", ".join(f["hidden"]), "",
              "Consent words beside the phone field (%s):" % f["counsel"].rstrip(".").lower(), "", "> %s" % f["consent"], "",
              "Thank-you page: %s" % f["thank_you"], ""]
    if f.get("snippet"):
        lines += ["Capture snippet (once on every page, before the closing body tag):", "", "```html", f["snippet"], "```", ""]
    lines += ["## FAQ", ""]
    for q, a in b["faq"]:
        lines += ["**%s**" % q, "", a, ""]
    lines += ["## Structured data", "", "```html", b["schema_tag"], "```", "", "## Before it ships", ""]
    lines += ["- %s" % c for c in b["checks"]]
    if b.get("findings"):
        lines += ["", "## Copy checks", ""] + ["- %s" % x for x in b["findings"]]
    return "\n".join(lines) + "\n"
