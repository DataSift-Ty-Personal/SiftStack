"""The business brief: one place that holds what the business is, where it works, what a seller gets, its proof,
its voice and what it never says, every fact with its source.

Every model draft gets the part of it that fits the job (inbound/drafts.py adds text_for(purpose) to each prompt),
so ads, posts, pages, emails and replies stop being generic. Nothing in it is inferred:
  - the profile's own fields (the business, the service area, business.founded, the facts block, the owner's bio);
  - the owner's own lines ("Fact: we have bought 140 houses since 2019", "Story: ..."), kept with the source
    "owner, <date>";
  - plain statements on the business's own site (a founded year, "family owned", the towns it buys in), with the
    page's address as the source. A marketing claim ("best", "fastest", "highest") is never a fact, and a number a
    page states is only something to confirm: numbers come from the owner or the profile.
A fact without a source is left out and becomes a question for the owner (the `missing` list).

Kept in the inbound history as the kv entry "site_brief" (the owner's answers and the site's statements). The
profile part is read fresh on every load, so a profile change shows at once. Portable: standard library plus
`from . import ...`; the history store, the profile reader and the house rules are imported lazily, so the brief
also works in a skill folder that carries none of them.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone

from . import avatars, textrules

KV_KEY = "site_brief"
CAP = 1200                      # characters text_for may add to one prompt
PURPOSES = ("ad", "post", "page", "email", "gbp", "video", "review", "general")
STORY_PLACEHOLDER = "[A real closing story from the owner goes here]"

SUPERLATIVE = re.compile(
    r"\b(best|fastest|highest|top[- ]rated|top|#\s?1|number one|no\.? ?1|leading|premier|largest|biggest|lowest|"
    r"cheapest|unbeatable|most trusted|trusted by|guarantee\w*|award[- ]winning|world[- ]class|unmatched|second to "
    r"none|ultimate|perfect|amazing|incredible|hassle[- ]free|stress[- ]free|any condition|any situation)\b", re.I)
MONEY = re.compile(r"\$\s?\d|\b\d[\d,.]*\s?(?:dollars|grand)\b|\b\d+k\b", re.I)
PHONE = re.compile(r"\(?\b\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
HANDLE = re.compile(r"(?<![\w.])@[A-Za-z0-9_]{3,}")
YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
FOUNDED = re.compile(r"\b(?:founded|established|started|opened|in business since|buying houses since|serving [a-z ,]{0,40}"
                     r"since|since)\s+(?:in\s+)?(19[5-9]\d|20[0-4]\d)\b", re.I)
OWNED = re.compile(r"\b(family[- ](?:owned|run|operated)(?: and (?:operated|run))?|locally[- ]owned(?: and operated)?|"
                   r"veteran[- ]owned|wom[ae]n[- ]owned)\b", re.I)
SERVE = re.compile(r"\b(?:we (?:buy|purchase) (?:houses|homes|property|properties|real estate)|we serve|serving|"
                   r"areas? we serve|we work in|we buy in)\b", re.I)
COUNTY_NAME = re.compile(r"\b([A-Z][a-z]+(?: [A-Z][a-z]+)?) County\b")

# What the answer says it covers, so the matching question for the owner goes away.
COVERS = {
    "houses": re.compile(r"\b\d[\d,]*\+?\s+(?:houses|homes|properties|deals|families|sellers)\b|"
                         r"\b(?:bought|purchased|closed on|closed)\s+(?:over |more than |about |nearly )?\d", re.I),
    "founded": re.compile(r"\b(?:since|in)\s+(?:19|20)\d{2}\b|\bfounded\b|\bstarted (?:buying|the|our|in)\b|"
                          r"\b\d+\s+years\b", re.I),
    "area": re.compile(r"\bcount(?:y|ies)\b", re.I),
    "bio": re.compile(r"\b(?:i am|i'm|my name is|grew up|was born|born and raised|raised in|i have lived|i've lived|"
                      r"our owner|the owner)\b", re.I),
}
NEVER = [
    "Never say or imply the reader is in a hard situation (behind on payments, facing foreclosure, an inheritance, a "
    "divorce, a death); talk about the house and what the company does.",
    "Never offer to stop or delay a foreclosure, and never imply it.",
    "Never state a price, an offer amount or any dollar figure.",
    "Never name the list a seller came from (foreclosure, probate, tax sale, lien, code violation, eviction, divorce or "
    "obituary records).",
    "Never confirm a seller's private facts in public: that they sold to us, why, a death or money trouble.",
    "Never guarantee a price, a closing date or a result, and never say a sale avoids probate.",
    "Never invent a number, a review, a name or a result.",
]
NEVER_PROMISE = ["a price before the house is seen", "a closing date before the title work is done",
                 "to stop or delay a foreclosure", "that a sale avoids probate", "any result"]
TONE = "plain, warm and local; a fifth-grade reading level; complete sentences; no hype"
FACT_WORDS = {"houses_bought": "Has bought %s houses.", "years": "Has been buying houses for %s years.",
              "reviews": "Has %s reviews.", "days_to_close": "Can close in about %s days."}


# ---------------------------------------------------------------------- small helpers
def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _norm(text) -> str:
    return " ".join(textrules.strip_dashes(str(text or "")).split()).strip()


def _sentence(text: str) -> str:
    t = textrules.sentence_case(_norm(text).rstrip(" ,;:"))
    return t if not t or t[-1] in ".!?" else t + "."


def _sentences(text: str) -> list[str]:
    t = " ".join(str(text or "").split())
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", t) if s.strip()]


def _area(profile: dict) -> dict:
    a = (profile or {}).get("service_area") or {}
    counties = []
    for c in a.get("counties") or []:
        c = _norm(c)
        if c:
            counties.append(c if c.lower().endswith("county") else "%s County" % c)
    cities = [_norm(c) for c in a.get("cities") or [] if _norm(c)]
    st = _norm(a.get("state") or (((profile or {}).get("business") or {}).get("address") or {}).get("state") or "")
    return {"counties": counties, "cities": cities, "state": st}


def _join(items: list[str], conj: str = "and") -> str:
    items = [x for x in items if x]
    if len(items) <= 1:
        return "".join(items)
    return "%s %s %s" % (", ".join(items[:-1]), conj, items[-1])


def _where(area: dict, cities: int = 6) -> str:
    bits = []
    if area["cities"]:
        shown = area["cities"][:cities]
        more = len(area["cities"]) - len(shown)
        bits.append("%s and %d more" % (", ".join(shown), more) if more > 0 else _join(shown))
    if area["counties"]:
        bits.append(_join(area["counties"]))
    where = "; ".join(bits)
    if where and area["state"]:
        where += ", %s" % area["state"]
    return where


def _house_rules() -> list[str]:
    """The house rules every draft carries (inbound/drafts.HOUSE), one line each; [] in a folder without them."""
    try:
        from . import drafts
    except ImportError:  # a skill folder without the drafting module
        return []
    out: list[str] = []
    for line in str(drafts.HOUSE).splitlines()[1:]:
        s = line.strip()
        if s.startswith("- "):
            out.append(s[2:].strip())
        elif s and out:
            out[-1] = "%s %s" % (out[-1], s)
    return out


# ---------------------------------------------------------------------- what the owner and the site say
def parse_answers(answers, today: date | None = None) -> tuple[list[dict], list[str]]:
    """The owner's lines as facts: ([{text, source, kind, state}], notes on what was left out). A text block keeps
    only lines that start with "Fact:" or "Story:"; a list keeps every line (a "Story:" prefix marks a story).
    A marketing claim, a dollar figure or a phone number, email or social handle is left out with a note."""
    day = (today or date.today()).isoformat()
    lines: list = []
    loose = False
    if isinstance(answers, str):
        lines = answers.splitlines()
    elif isinstance(answers, (list, tuple)):
        lines, loose = list(answers), True
    out: list[dict] = []
    notes: list[str] = []
    seen: set[str] = set()
    for raw in lines:
        if isinstance(raw, dict):
            text = _norm(raw.get("text"))
            if text and text.lower() not in seen:
                seen.add(text.lower())
                out.append({"text": text, "source": str(raw.get("source") or "owner, %s" % day),
                            "kind": str(raw.get("kind") or "fact"), "state": "confirmed"})
            continue
        line = str(raw or "").strip()
        m = re.match(r"^\s*[-*]?\s*(fact|story)\s*:\s*(.+)$", line, re.I | re.S)
        if m:
            kind, text = ("story" if m.group(1).lower() == "story" else "fact"), m.group(2)
        elif loose and line:
            kind, text = "fact", line
        else:
            continue
        text = _sentence(text)
        if not text or text.lower() in seen:
            continue
        if SUPERLATIVE.search(text):
            notes.append("left out '%s': a claim like '%s' is not a fact a draft may state" % (
                text[:80], SUPERLATIVE.search(text).group(0)))
            continue
        if MONEY.search(text):
            notes.append("left out '%s': drafts never state a price or a dollar figure" % text[:80])
            continue
        if PHONE.search(text) or EMAIL.search(text) or HANDLE.search(text):
            notes.append("left out '%s': a phone, an email or a handle belongs in the profile, not in a fact" % text[:80])
            continue
        seen.add(text.lower())
        if kind == "fact":
            for k, rx in COVERS.items():
                if rx.search(text):
                    kind = k
                    break
        out.append({"text": text, "source": "owner, %s" % day, "kind": kind, "state": "confirmed"})
    return out, notes


def _page_texts(pg: dict) -> list[str]:
    out = [str(pg.get("title") or ""), str(pg.get("description") or "")]
    for key in ("h1", "h2", "h3", "paragraphs"):
        out += [str(x) for x in (pg.get(key) or []) if x]
    if pg.get("text"):
        out.append(str(pg["text"]))
    return [x for x in out if x.strip()]


def site_facts(pages, profile: dict | None = None) -> tuple[list[dict], int]:
    """Plain statements on the business's own pages: (facts, how many marketing claims were left out). Each fact
    carries the page's address as its source; a founded year is only 'verify' (numbers come from the owner)."""
    area = _area(profile or {})
    names = sorted(set(area["cities"] + area["counties"]), key=len, reverse=True)
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    claims = 0
    for pg in pages or []:
        if not isinstance(pg, dict):
            continue
        url = str(pg.get("url") or "")
        for block in _page_texts(pg):
            for s in _sentences(block):
                if len(s) > 400:
                    continue
                if SUPERLATIVE.search(s):
                    claims += 1
                    continue
                if MONEY.search(s) or PHONE.search(s) or EMAIL.search(s):
                    continue
                m = OWNED.search(s)
                if m:
                    phrase = re.sub(r"[- ]+", " ", m.group(1).lower())
                    key = ("owned", phrase)
                    if key not in seen:
                        seen.add(key)
                        out.append({"text": "The business is %s." % phrase, "source": url, "kind": "owned",
                                    "state": "site"})
                m = FOUNDED.search(s)
                if m:
                    key = ("founded", m.group(1))
                    if key not in seen:
                        seen.add(key)
                        out.append({"text": "The site says the business started in %s." % m.group(1), "source": url,
                                    "kind": "founded", "state": "verify", "year": int(m.group(1))})
                if SERVE.search(s):
                    found = [n for n in names if re.search(r"(?<![A-Za-z])%s(?![A-Za-z])" % re.escape(n), s)]
                    found += ["%s County" % c for c in COUNTY_NAME.findall(s) if "%s County" % c not in found]
                    found = [f for i, f in enumerate(found) if f not in found[:i]]
                    if found:
                        key = ("area", "|".join(sorted(found)))
                        if key not in seen:
                            seen.add(key)
                            out.append({"text": "Buys houses in %s." % _join(found), "source": url, "kind": "area",
                                        "state": "site"})
    return out, claims


# ---------------------------------------------------------------------- the brief
def build(profile: dict, pages=None, answers=None, *, page_facts=None, today: date | None = None) -> dict:
    """The brief from the profile, the business's own pages (siteaudit.crawl(...)["pages"]) and the owner's lines.
    page_facts are statements read from the site before (kept when no new crawl is given)."""
    p = profile or {}
    b = p.get("business") or {}
    voice = p.get("voice") or {}
    area = _area(p)
    name = _norm(b.get("name"))
    brand = _norm(voice.get("brand_line"))
    owners, notes = parse_answers(answers or [], today)
    fresh, claims = site_facts(pages, p) if pages else ([], 0)
    site = list(fresh) if pages else [dict(x) for x in page_facts or [] if isinstance(x, dict)]
    if claims:
        notes.append("%d marketing claim%s on the site (best, fastest, highest and the like) %s left out: a claim "
                     "is not a fact" % (claims, "" if claims == 1 else "s", "was" if claims == 1 else "were"))
    proof: list[dict] = []
    founded, founded_source = None, ""
    try:
        if b.get("founded") not in (None, ""):
            founded, founded_source = int(str(b.get("founded")).strip()[:4]), "profile (business.founded)"
    except ValueError:
        founded = None
    if founded:
        proof.append({"text": "Founded in %d." % founded, "source": founded_source, "kind": "founded",
                      "state": "confirmed"})
    for k, v in (p.get("facts") or {}).items():
        if v in (None, ""):
            continue
        words = FACT_WORDS.get(str(k))
        text = words % v if words else _sentence("%s: %s" % (str(k).replace("_", " "), v))
        proof.append({"text": text, "source": "profile (facts.%s)" % k, "kind": "houses" if k == "houses_bought" else
                      ("founded" if k == "years" else "fact"), "state": "confirmed"})
    bio = _norm(b.get("owner_bio"))
    if bio:
        proof.append({"text": _sentence(bio), "source": "profile (business.owner_bio)", "kind": "bio",
                      "state": "confirmed"})
    for a in owners:
        proof.append(dict(a))
        if not founded:
            m = re.search(r"\b(?:since|in)\s+(19[5-9]\d|20[0-4]\d)\b", a["text"]) if a["kind"] in ("founded", "houses") \
                else None
            if m:
                founded, founded_source = int(m.group(1)), a["source"]
    for f in site:
        if any(f["text"].lower() == x["text"].lower() for x in proof):
            continue
        proof.append(dict(f))
    covered = {x["kind"] for x in proof if x.get("state") == "confirmed"}
    covered |= {k for a in owners for k, rx in COVERS.items() if rx.search(a["text"])}
    missing: list[dict] = []
    if not founded and "founded" not in covered:
        missing.append({"key": "founded", "question": "When did the business start buying houses? Reply 'Fact: we "
                                                      "started buying houses in <year>'."})
    for f in site:
        if f.get("state") == "verify" and f.get("year") and f.get("year") != founded:
            missing.append({"key": "verify_founded",
                            "question": "Your site says the business started in %d. Is that right? Reply 'Fact: we "
                                        "started buying houses in %d' to confirm it." % (f["year"], f["year"])})
            break
    if "houses" not in covered:
        missing.append({"key": "houses", "question": "How many houses has the business bought, and since when? Reply "
                                                     "'Fact: we have bought <number> houses since <year>'."})
    if "story" not in covered:
        missing.append({"key": "story", "question": "A real closing story in the owner's words (first name and town "
                                                    "only, with the seller's written permission). Reply 'Story: ...'."})
    if not area["counties"]:
        missing.append({"key": "area", "question": "Which counties does the business buy in? Set "
                                                   "service_area.counties in the profile."})
    if not bio and "bio" not in covered:
        missing.append({"key": "bio", "question": "A short bio of the owner: where they grew up and how long they "
                                                  "have bought houses here. Set business.owner_bio in the profile, "
                                                  "or reply 'Fact: ...'."})
    if not _norm(b.get("owner_first_name") or voice.get("sender_first_name")):
        missing.append({"key": "owner", "question": "The owner's first name, the person who signs the posts and "
                                                    "replies (business.owner_first_name)."})
    elif not _norm(b.get("owner_role")):
        missing.append({"key": "role", "question": "The owner's role (owner, founder or partner): business.owner_role."})
    desc = _norm(b.get("description"))
    summary = desc or (("%s, %s." % (name, brand)) if name and brand else (name + "." if name else ""))
    return {
        "built": _now(),
        "business": {"name": name, "summary": summary, "founded": founded, "founded_source": founded_source,
                     "owner_first_name": _norm(b.get("owner_first_name") or voice.get("sender_first_name")),
                     "owner_name": _norm(b.get("owner_name")), "owner_role": _norm(b.get("owner_role")),
                     "cities": area["cities"], "counties": area["counties"], "state": area["state"],
                     "site": _norm(b.get("site")), "phone": _norm(b.get("phone"))},
        "offer": {"service_name": _norm(b.get("service_name")), "description": desc, "never_promise": list(NEVER_PROMISE)},
        "proof": proof,
        "voice": {"sender_first_name": _norm(voice.get("sender_first_name") or b.get("owner_first_name")),
                  "brand_line": brand, "tone": TONE,
                  "profile": {k: v for k, v in voice.items() if k not in ("sender_first_name", "brand_line")}},
        "never": list(NEVER) + _house_rules(),
        "audience": [{"id": aid, "name": avatars.name_of(aid), "situation": avatars.get(aid).get("situation") or ""}
                     for aid in avatars.ORDER],
        "missing": missing,
        "notes": notes,
        "_inputs": {"answers": [a for a in proof if a.get("source", "").startswith("owner")],
                    "page_facts": site},
    }


# ---------------------------------------------------------------------- the store
def _db_exists() -> bool:
    try:
        from . import history
    except ImportError:  # a skill folder keeps no inbound history
        return False
    return (history.data_dir() / "inbound.db").exists()


def saved() -> dict:
    """What was saved: {"saved", "answers", "page_facts", "brief"}, or {} (never creates the store)."""
    if not _db_exists():
        return {}
    try:
        from . import history
    except ImportError:
        return {}
    try:
        rec = json.loads(history.kv_get(KV_KEY) or "{}")
    except Exception:  # noqa: BLE001  (a broken store reads as nothing saved)
        return {}
    return rec if isinstance(rec, dict) else {}


def save(brief: dict) -> dict:
    """Keeps the brief (and the owner's answers and the site's statements it was built from) in the inbound history,
    as the kv entry "site_brief". A folder without the history (a skill) keeps nothing: write markdown() instead."""
    try:
        from . import history
    except ImportError:
        return brief
    inputs = brief.get("_inputs") or {}
    rec = {"saved": _now(), "answers": inputs.get("answers") or [], "page_facts": inputs.get("page_facts") or [],
           "brief": brief}
    history.kv_set(KV_KEY, json.dumps(rec))
    return brief


def _profile() -> dict:
    try:
        from . import profile as prof
    except ImportError:  # a skill folder without the profile reader
        return {}
    try:
        return prof.load()
    except Exception:  # noqa: BLE001
        return {}


def load(profile: dict | None = None) -> dict:
    """The brief: the profile read fresh (or the one given) with the owner's saved answers and the site's saved
    statements. Nothing saved builds one from the profile alone."""
    rec = saved()
    p = profile if profile is not None else _profile()
    if ((p or {}).get("business") or {}).get("name"):
        return build(p, answers=rec.get("answers") or [], page_facts=rec.get("page_facts") or [])
    if isinstance(rec.get("brief"), dict):
        return rec["brief"]
    return build(p or {})


# ---------------------------------------------------------------------- what a draft gets
def _proof_lines(brief: dict, n: int = 4) -> list[str]:
    out = []
    founded = ((brief.get("business") or {}).get("founded"))
    for f in brief.get("proof") or []:
        if f.get("state") not in ("confirmed", "site") or f.get("kind") == "story":
            continue
        if founded and f.get("kind") == "founded" and str(founded) in f.get("text", ""):
            continue                    # the founded line already says it
        out.append("- Fact: %s (source: %s)" % (f["text"].rstrip("."), f.get("source") or "the owner"))
        if len(out) >= n:
            break
    return out


def text_for(purpose: str = "general", brief: dict | None = None) -> str:
    """A compact block (at most CAP characters) with the facts and voice a draft for this purpose needs. '' when
    the brief knows no business. A review reply gets the name, the sender and the private-facts rule, no proof."""
    purpose = purpose if purpose in PURPOSES else "general"
    try:
        br = brief if brief is not None else load()
    except Exception:  # noqa: BLE001
        return ""
    bz = (br or {}).get("business") or {}
    name = bz.get("name") or ""
    if not name:
        return ""
    voice = br.get("voice") or {}
    sender = voice.get("sender_first_name") or bz.get("owner_first_name") or ""
    where = _where({"cities": bz.get("cities") or [], "counties": bz.get("counties") or [],
                    "state": bz.get("state") or ""})
    lines: list[tuple[int, str]] = [(0, "About the business (state only these facts and never add to them):")]
    if purpose == "review":
        lines.append((0, "- %s%s." % (name, (", in %s" % where) if where else "")))
        if sender:
            lines.append((0, "- Replies are signed by %s." % sender))
        lines.append((0, "- Never confirm a seller's private facts in a public reply (that they sold to us, why, a "
                         "death or money trouble). Thank them by first name and stop there."))
        lines.append((1, "- Voice: %s." % TONE))
    else:
        summary = (bz.get("summary") or "").rstrip(".")
        lines.append((0, "- %s: %s." % (name, summary) if summary and summary.lower() != name.lower() else "- %s." % name))
        if where:
            lines.append((0, "- Works in: %s." % where))
        if bz.get("founded"):
            lines.append((2, "- Founded: %s." % bz["founded"]))
        if sender:
            role = bz.get("owner_role") or ""
            lines.append((1, "- Owner: %s%s." % (sender, (" (%s)" % role) if role else "")))
        offer = (br.get("offer") or {}).get("service_name") or ""
        if offer and purpose != "email":
            lines.append((2, "- The offer: %s." % offer))
        lines += [(3, x) for x in _proof_lines(br, 3 if purpose in ("ad", "gbp") else 4)]
        if purpose in ("page", "post", "video", "general"):
            names = [a["name"].lower() for a in br.get("audience") or []]
            if names:
                lines.append((5, "- Sellers it helps: %s." % _join(names)))
        lines.append((1, "- Voice: %s%s." % (TONE, ("; sign as %s, %s" % (sender, voice.get("brand_line")))
                                             if sender and voice.get("brand_line") else
                                             ("; sign as %s" % sender if sender else ""))))
        lines.append((0, "- Never promise %s." % _join((br.get("offer") or {}).get("never_promise") or NEVER_PROMISE,
                                                       "or")))
        lines.append((0, "- Never name the list a seller came from, and never confirm a seller's private facts."))
        if purpose == "ad":
            lines.append((1, "- Ads describe the house and the company, never the reader's situation."))
        if purpose in ("page", "post") and any(m.get("key") == "story" for m in br.get("missing") or []):
            lines.append((1, "- No closing story was given: where one would go, write %s instead of inventing one."
                          % STORY_PLACEHOLDER))
    kept = list(lines)
    text = "\n".join(x for _, x in kept)
    while len(text) > CAP and any(r > 0 for r, _ in kept):
        worst = max(r for r, _ in kept)
        idx = max(i for i, (r, _) in enumerate(kept) if r == worst)
        kept.pop(idx)
        text = "\n".join(x for _, x in kept)
    if len(text) > CAP:
        text = text[:CAP].rsplit("\n", 1)[0]
    return text


def facts(brief: dict | None = None) -> list[str]:
    """The statements a draft may state, one line each: the business, where it works, its founded year and owner,
    and every confirmed or site-sourced fact. A number a page states is never here until the owner confirms it."""
    try:
        br = brief if brief is not None else load()
    except Exception:  # noqa: BLE001
        return []
    bz = (br or {}).get("business") or {}
    name = bz.get("name") or ""
    if not name:
        return []
    out: list[str] = []
    brand = ((br.get("voice") or {}).get("brand_line") or "").rstrip(".")
    if brand:
        out.append("%s is %s." % (name, brand))
    if bz.get("summary") and bz["summary"].rstrip(".").lower() != name.lower():
        out.append(_sentence(bz["summary"]))
    where = _where({"cities": bz.get("cities") or [], "counties": bz.get("counties") or [],
                    "state": bz.get("state") or ""}, cities=99)
    if where:
        out.append("%s buys houses in %s." % (name, where))
    if bz.get("founded"):
        out.append("%s was founded in %s." % (name, bz["founded"]))
    if bz.get("owner_first_name") and bz.get("owner_role"):
        out.append("%s is the %s of %s." % (bz["owner_first_name"], bz["owner_role"], name))
    for f in br.get("proof") or []:
        if f.get("state") in ("confirmed", "site") and f.get("text") and f["text"] not in out:
            out.append(f["text"])
    return out


def story(brief: dict | None = None) -> str:
    """The owner's closing story, when one was given ('' otherwise)."""
    br = brief if brief is not None else load()
    for f in (br or {}).get("proof") or []:
        if f.get("kind") == "story" and f.get("text"):
            return f["text"]
    return ""


# ---------------------------------------------------------------------- for a person
def markdown(brief: dict) -> str:
    bz = brief.get("business") or {}
    name = bz.get("name") or "the business"
    out = ["# Business brief: %s" % name, "", "Every model draft gets the part of this brief that fits its job. Each "
           "fact carries its source; anything without one is a question for the owner at the bottom.", "",
           "## What it is", "", bz.get("summary") or "(no description in the profile: business.description)", ""]
    where = _where({"cities": bz.get("cities") or [], "counties": bz.get("counties") or [],
                    "state": bz.get("state") or ""}, cities=99)
    out += ["## Where it works", "", where or "(no service area in the profile)", ""]
    if bz.get("founded"):
        out += ["Founded: %s (source: %s)." % (bz["founded"], bz.get("founded_source") or "profile"), ""]
    owner = bz.get("owner_name") or bz.get("owner_first_name")
    if owner:
        out += ["Owner: %s%s." % (owner, (", %s" % bz["owner_role"]) if bz.get("owner_role") else ""), ""]
    offer = brief.get("offer") or {}
    out += ["## The offer", "", "%s." % (offer.get("service_name") or "(no service name: business.service_name)"),
            "", "Never promised: %s." % _join(offer.get("never_promise") or NEVER_PROMISE, "or"), ""]
    out += ["## Proof", ""]
    rows = brief.get("proof") or []
    if rows:
        out += ["| Fact | Source | State |", "| --- | --- | --- |"]
        for f in rows:
            out.append("| %s | %s | %s |" % (f["text"].replace("|", "/"), f.get("source") or "", {
                "confirmed": "confirmed", "site": "on the site", "verify": "to confirm"}.get(f.get("state"), "")))
    else:
        out.append("No proof yet: the owner's answers below fill it.")
    v = brief.get("voice") or {}
    out += ["", "## Voice", "", "Tone: %s." % (v.get("tone") or TONE)]
    if v.get("sender_first_name"):
        out.append("Signed by %s%s." % (v["sender_first_name"], (", %s" % v["brand_line"]) if v.get("brand_line") else ""))
    out += ["", "## Never say", ""] + ["- %s" % x for x in brief.get("never") or NEVER]
    out += ["", "## Who it helps", ""] + ["- %s: %s" % (a["name"], a["situation"]) for a in brief.get("audience") or []]
    out += ["", "## What the brief still needs", ""]
    out += ["- %s" % m["question"] for m in brief.get("missing") or []] or ["- Nothing: every section has a source."]
    if brief.get("notes"):
        out += ["", "## Left out", ""] + ["- %s" % n for n in brief["notes"]]
    return "\n".join(out).rstrip() + "\n"


def summary_lines(brief: dict) -> list[str]:
    """Short lines for a Slack answer: what the brief holds and what it lacks."""
    bz = brief.get("business") or {}
    proof = brief.get("proof") or []
    confirmed = sum(1 for f in proof if f.get("state") == "confirmed")
    site = sum(1 for f in proof if f.get("state") == "site")
    out = ["%s: %d fact%s from the owner and the profile, %d from the business's own site." % (
        bz.get("name") or "The business", confirmed, "" if confirmed == 1 else "s", site)]
    where = _where({"cities": bz.get("cities") or [], "counties": bz.get("counties") or [],
                    "state": bz.get("state") or ""})
    if where:
        out.append("Works in %s." % where)
    miss = brief.get("missing") or []
    if miss:
        out.append("Still needs %d answer%s from the owner:" % (len(miss), "" if len(miss) == 1 else "s"))
        out += ["- %s" % m["question"] for m in miss[:6]]
    return out
