"""AI answer visibility: when a homeowner asks an AI assistant "who are the best cash home buyers in
Knoxville", is the business named, who is named instead, and which pages do the answers cite?

Portable: standard library plus requests, no SiftStack imports (the community skills carry this file).

Method (docs/inbound/local-seo-playbook.md, AI answers): a fixed set of seller prompts built from the service
area, asked of two kinds of answer engine:
- Google's AI Mode, read through SerpApi (engine google_ai_mode, SERPAPI_KEY, one search an answer,
  searched from the service area's main city). SerpApi keeps an identical query for an hour and serves
  it again for free, so AI Mode is asked once per prompt per check; the trend over checks is the read.
- A model that searches the web live, reached through OpenRouter with its web search on (a model slug
  ending ":online", OPENROUTER_API_KEY; every call carries data_collection "deny"), asked `runs` times,
  because model answers vary run to run (repeat runs overlap only 20 to 33% in published studies).
The engines' own consumer apps can answer differently, so this is a steady proxy to watch over time,
not the app itself. A business named in half the answers is doing well; one in ten is a warning.

The business's name never goes into a prompt: the prompts name only places, and the name is matched
in the answers on this machine. The cited sources are the next citation targets (directories, lists,
local news) for the citation work.

Round 4 (prompt_rows, fact_check, content_gaps, cited_pages):
- 10 to 25 seller questions a homeowner asks when ready to choose a buyer, from the avatars (the question bank
  below, each tagged with its avatars.ORDER id) and the keyword map's question rows (passed in by the caller).
- An answer that links our site is counted apart from one that only names us (linked, unlinked).
- An answer that names us is checked against the profile: the phone, the city or state, and what we do (an
  answer that calls us a realtor, an agent or a lender, or says we list houses, is wrong). Each wrong fact is a
  finding carrying the answer's own words.
- Every question no engine names us in is a content gap (content_gaps; draft_content_gaps hands each to the
  content plan once), and every page the answers cite is kept by URL (cited_pages) for the link prospects.
"""
from __future__ import annotations

import os
import re
from collections import Counter

import requests

from . import nap

API = "https://openrouter.ai/api/v1/chat/completions"
GOOGLE_AI_MODE = "google_ai_mode"      # the engine name for Google's AI Mode through SerpApi
ASK = None        # tests set a fake: ASK(engine, prompt) -> {"text", "urls", "usd"}
URL_RX = re.compile(r"https?://[^\s)\]>\"']+")
MAX_REFS = 12            # sources read from one AI Mode answer (each Google redirect link is one quick request)

STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}


MAX_PROMPTS = 25
# The seller questions, as a homeowner ready to choose a buyer asks them. The first question sentence of each is
# what an email quotes, so it names the place on its own. avatar is an avatars.ORDER id or "general" (a test pins
# the ids to inbound/avatars.py; this module imports no SiftStack module).
GENERAL_QUESTIONS = (
    "Who are the best cash home buyers in {city}, {state}?",
    "Who buys houses for cash in {city2} {state}? I need to sell fast.",
    "We buy houses companies in {city} {state}: which ones are legitimate?",
    "Is it better to sell my house to a cash buyer or list it with an agent in {county}, {state}?",
)
AVATAR_QUESTIONS = (          # (avatar, question): the first seven ask one each, the next seven a second each
    ("inherited", "How do I sell an inherited house fast in {county}, {state}, and who can buy it?"),
    ("repairs", "Can I sell a house with code violations in {city} {state}? Which companies buy them?"),
    ("landlord", "Who buys rental houses with tenants still in them in {city}, {state}?"),
    ("vacant", "Who buys vacant houses for cash in {county}, {state}?"),
    ("moving", "Who buys houses as is in {city}, {state}? I am moving and need to sell quickly."),
    ("coowned", "Who buys a house that two owners want to sell as is in {county}, {state}?"),
    ("deadline", "Who can buy my house in {city}, {state} and close by a set date?"),
    ("inherited", "Is it better to sell an inherited house as is in {county}, {state}?"),
    ("repairs", "Who buys houses that need major repairs in {city}, {state}?"),
    ("landlord", "How can a landlord sell a rental house fast in {county}, {state}?"),
    ("vacant", "What is the fastest way to sell an empty house in {city}, {state}?"),
    ("moving", "How do I sell a parent's house in {city}, {state} after they move to assisted living?"),
    ("coowned", "How do siblings sell a house they own together in {county}, {state}?"),
    ("deadline", "Who buys houses fast for cash in {county}, {state} when time is short?"),
    ("inherited", "Who buys houses in probate in {county}, {state}?"),
    ("repairs", "Can I sell a house with a bad roof or foundation as is in {city}, {state}?"),
    ("landlord", "Who buys rental properties with problem tenants in {city}, {state}?"),
    ("vacant", "Who buys houses from owners who live out of state in {county}, {state}?"),
    ("moving", "Who buys houses fast in {city}, {state} when you are relocating for work?"),
    ("coowned", "How do you sell a house after a divorce in {county}, {state}?"),
    ("deadline", "Who buys houses for cash in {city}, {state} and closes in a week or two?"),
)
AVATAR_IDS = ("inherited", "repairs", "landlord", "vacant", "moving", "coowned", "deadline")


def _area(profile: dict) -> dict:
    area = profile.get("service_area") or {}
    cities = [c for c in area.get("cities") or [] if c] or ["my city"]
    counties = [c for c in area.get("counties") or [] if c]
    county = counties[0] if counties else cities[0]
    if counties and not county.lower().endswith(" county"):
        county += " County"
    return {"city": cities[0], "city2": cities[1] if len(cities) > 1 else cities[0], "county": county,
            "state": str(area.get("state", "") or ""), "cities": cities, "counties": counties}


def _fill(template: str, a: dict) -> str:
    q = template.format(city=a["city"], city2=a["city2"], county=a["county"], state=a["state"])
    q = " ".join(q.replace(" ,", ",").split()).replace(" ?", "?").replace(" :", ":").strip()
    return re.sub(r",\s*([?:.])", r"\1", q)           # no state given: "in Knoxville?" not "in Knoxville,?"


def keyword_question(row, profile: dict) -> dict | None:
    """A keyword map question row ({"keyword", "cluster"}, or a plain string) as a prompt row, the place added
    when the question names none."""
    if isinstance(row, dict):
        kw, cluster = str(row.get("keyword") or row.get("question") or ""), str(row.get("cluster") or "general")
    else:
        kw, cluster = str(row or ""), "general"
    kw = " ".join(kw.split()).strip(" ?.")
    if len(kw.split()) < 3:
        return None
    a = _area(profile)
    low = kw.lower()
    if not any(str(p).lower() in low for p in a["cities"] + a["counties"] if p):
        kw += " in %s, %s" % (a["city"], a["state"]) if a["state"] else " in %s" % a["city"]
    return {"prompt": kw[:1].upper() + kw[1:] + "?", "avatar": cluster if cluster in AVATAR_IDS else "general",
            "source": "keyword map"}


def prompt_rows(profile: dict, limit: int = 10, *, questions=None) -> list[dict]:
    """The seller questions for an install, each {"prompt", "avatar", "source"}: the first ten cover the two
    general questions, one question for each avatar and one from the keyword map (else the third general one);
    past ten come the rest of the keyword map's questions (`questions`: its rows whose intent is a question), the
    avatars' second and third questions and the last general one. At most 25 (25 without a keyword map)."""
    a = _area(profile)
    gen = [{"prompt": _fill(t, a), "avatar": "general", "source": "core"} for t in GENERAL_QUESTIONS]
    rows = [{"prompt": _fill(t, a), "avatar": av, "source": "core"} for av, t in AVATAR_QUESTIONS]
    first, rest = rows[:7], rows[7:]
    kws = [r for r in (keyword_question(q, profile) for q in questions or []) if r]
    order = gen[:2] + first + (kws[:1] or gen[2:3]) + (gen[2:3] if kws else []) + kws[1:9] + rest + gen[3:]
    out, seen = [], set()
    for r in order:
        key = r["prompt"].lower()
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out[:max(0, min(MAX_PROMPTS, int(limit)))]


def prompts(profile: dict, limit: int = 4) -> list[str]:
    """The prompts for an install, from its cities and counties (most important first): prompt_rows' words."""
    return [r["prompt"] for r in prompt_rows(profile, limit)]


def location_of(profile: dict) -> str:
    """The searcher's place for Google's AI Mode, in SerpApi's form: "Knoxville, Tennessee, United States"."""
    area = profile.get("service_area") or {}
    cities = [c for c in area.get("cities") or [] if c]
    if not cities:
        return ""
    st = str(area.get("state") or "").strip()
    state = STATE_NAMES.get(st.upper(), st)
    return ", ".join(x for x in (cities[0], state, "United States") if x)


def ask_openrouter(model: str, prompt: str, timeout: float = 120) -> dict:
    key = os.environ.get("OPENROUTER_API_KEY", "")
    if not key:
        raise RuntimeError("no OPENROUTER_API_KEY")
    body = {"model": model, "messages": [{"role": "user", "content": prompt}],
            "provider": {"data_collection": "deny"}, "usage": {"include": True}}
    r = requests.post(API, json=body, timeout=timeout,
                      headers={"Authorization": "Bearer %s" % key, "X-Title": "SiftStack AI visibility"})
    if r.status_code != 200:
        raise RuntimeError("OpenRouter answered HTTP %s: %s" % (r.status_code, r.text[:160]))
    j = r.json()
    msg = ((j.get("choices") or [{}])[0].get("message") or {})
    text = str(msg.get("content") or "")
    urls = []
    for a in msg.get("annotations") or []:
        u = ((a or {}).get("url_citation") or {}).get("url") or (a or {}).get("url")
        if u:
            urls.append(u)
    urls += [u for u in (j.get("citations") or []) if isinstance(u, str)]
    urls += URL_RX.findall(text)
    usd = float(((j.get("usage") or {}).get("cost")) or 0.0)
    return {"text": text, "urls": list(dict.fromkeys(urls)), "usd": usd}


def ai_mode_text(answer: dict) -> str:
    """The words of a google_ai_mode answer: every text block's snippet and any list items under it,
    or the reconstructed markdown when the blocks are missing."""
    parts: list[str] = []

    def walk(blocks):
        for b in blocks or []:
            if not isinstance(b, dict):
                continue
            for k in ("title", "snippet"):
                if b.get(k):
                    parts.append(str(b[k]))
            walk(b.get("list"))
            walk(b.get("text_blocks"))
    walk(answer.get("text_blocks"))
    return "\n".join(parts) or str(answer.get("reconstructed_markdown") or "")


def ask_google_ai_mode(prompt: str, location: str = "", serp=None) -> dict:
    """Google's AI Mode answer for a prompt, searched from `location`, through SerpApi."""
    from .serp import SerpApi, google_card, real_url
    s = serp or SerpApi()
    a = s.search({"engine": GOOGLE_AI_MODE, "q": prompt, "location": location}, fresh=True)
    links = [str(r.get("link")) for r in a.get("references") or [] if isinstance(r, dict) and r.get("link")]
    # Each source sits behind a Google redirect link, and Google's own business cards sit beside them: the redirect
    # is read for the real page, a card is no source (live 2026-12-08: every cited site read as google.com).
    text = ai_mode_text(a)
    seen = (links + URL_RX.findall(text))[:MAX_REFS]
    urls = [u for u in (real_url(x, http=getattr(s, "http", None)) for x in seen) if u and not google_card(u)]
    # s.usd is the price of one search (serp.SerpApi), and fresh=True means this search was paid
    return {"text": text, "urls": list(dict.fromkeys(urls)), "usd": s.usd}


def mentioned(text: str, urls: list[str], business: dict) -> tuple[bool, str]:
    """(named?, how) for the business in one answer: its site among the citations, its domain in the
    text, or its name written out (a near-exact match of the normalized name)."""
    dom = nap.domain(business.get("site", ""))
    if dom and any(nap.domain(u) == dom for u in urls):
        return True, "its site is cited"
    low = (text or "").lower()
    if dom and dom in low:
        return True, "its website is named"
    name = nap.name_key(business.get("name", ""))
    if name and len(name) >= 6 and name in nap.name_key(text):
        return True, "its name is written"
    return False, ""


def named_competitors(text: str, competitors: list[str]) -> list[str]:
    key = nap.name_key(text)
    return [c for c in competitors if c and len(nap.name_key(c)) >= 6 and nap.name_key(c) in key]


def answers_planned(engines: list[str], runs: int, limit: int) -> int:
    """How many answers a check asks for: Google's AI Mode once a prompt, each model `runs` times."""
    return sum(limit * (1 if e == GOOGLE_AI_MODE else runs) for e in engines)


def estimate(engines: list[str], runs: int, n: int, *, model_usd: float = 0.02, ai_mode_usd: float = 0.01) -> float:
    """What a check of n questions costs before it runs: Google's AI Mode at one search a question, each model
    `runs` answers a question at model_usd (a web-search model answer runs about 2 cents)."""
    return round(sum(n * (ai_mode_usd if e == GOOGLE_AI_MODE else runs * model_usd) for e in engines), 4)


def _clean_url(u: str) -> str:
    return str(u or "").split("#", 1)[0].rstrip("/").strip()


def run(profile: dict, engines: list[str], *, runs: int = 3, limit: int = 4, competitors: list[str] | None = None,
        max_usd: float = 2.0, questions=None, brief_facts=None) -> dict:
    """Every question asked of every engine (models `runs` times, Google's AI Mode once). Stops when max_usd is
    reached and says so. questions: the keyword map's question rows (prompt_rows); brief_facts: the business
    brief's facts, read for any phone they give (fact_check)."""
    business = profile.get("business") or {}
    own = nap.domain(business.get("site", ""))
    where = location_of(profile)
    rows, usd, stopped = [], 0.0, ""
    for pr in prompt_rows(profile, limit, questions=questions):
        p = pr["prompt"]
        for e in engines:
            for i in range(1 if e == GOOGLE_AI_MODE else runs):
                if usd >= max_usd:
                    stopped = "the $%.2f limit for this check was reached" % max_usd
                    break
                try:
                    if ASK:
                        a = ASK(e, p)
                    elif e == GOOGLE_AI_MODE:
                        a = ask_google_ai_mode(p, where)
                    else:
                        a = ask_openrouter(e, p)
                except Exception as exc:  # noqa: BLE001  (one engine down never stops the rest)
                    rows.append({"prompt": p, "avatar": pr["avatar"], "model": e, "run": i + 1, "error": str(exc)[:160]})
                    continue
                usd += float(a.get("usd") or 0)
                text, urls = a.get("text", ""), list(a.get("urls") or [])
                ok, how = mentioned(text, urls, business)
                cleaned = list(dict.fromkeys(_clean_url(u) for u in urls if _clean_url(u).startswith("http")))
                linked = bool(own) and any(nap.domain(u) == own for u in cleaned)
                rows.append({"prompt": p, "avatar": pr["avatar"], "model": e, "run": i + 1, "named": ok, "how": how,
                             "linked": linked, "competitors": named_competitors(text, competitors or []),
                             "domains": sorted({nap.domain(u) for u in urls if nap.domain(u)}),
                             "cited": [u for u in cleaned if nap.domain(u) != own][:15],
                             "findings": fact_check(text, profile, brief_facts=brief_facts) if ok else []})
    return {"rows": rows, "usd": round(usd, 4), "stopped": stopped, "summary": summarize(rows, business)}


# ---------------------------------------------------------------------- what an answer says about us
PHONE_RX = re.compile(r"(?<![\d])(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?![\d])")
STATE_ABBR = {v.lower(): k for k, v in STATE_NAMES.items()}
ROLE_RX = re.compile(r"\b(real estate agents?|realtors?|realty firm|real estate brokers?|brokerage|listing agents?|"
                     r"mortgage lenders?|mortgage brokers?|lenders?|loan officers?|lists? (?:homes|houses|properties)|"
                     r"listing (?:homes|houses|properties|your (?:home|house))|will list)\b", re.I)
NEGATION_RX = re.compile(r"\b(not|no|never|unlike|instead of|rather than|without|isn'?t|aren'?t|don'?t|doesn'?t|"
                         r"skip\w*|avoid\w*|sav(?:e|es|ing) on|bypass\w*|vs\.?|versus|compared (?:to|with)|than|"
                         r"cut(?:ting)? out|no need)\b", re.I)
BASED_RX = re.compile(r"\b(?:based|located|headquartered|offices?)\s+(?:in|out of)\s+"
                      r"([A-Z][A-Za-z.'-]+(?:\s+[A-Z][A-Za-z.'-]+){0,3})")
CITY_ST_RX = re.compile(r"\b([A-Z][a-z]+(?: [A-Z][a-z]+){0,2}),\s*(%s)\b" % "|".join(
    sorted(list(STATE_NAMES) + list(STATE_NAMES.values()), key=len, reverse=True)))
POINTS_BACK = re.compile(r"(They|It|Its|Their|The company|The team|This company)\b")
LIST_LINE = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+")


def _about_us(text: str, business: dict) -> list[str]:
    """The stretches of an answer about the business: a list line or a short line that names it, whole; in a
    paragraph, the sentence that names it and the next one when it points back (They, It, The company)."""
    dom = nap.domain(business.get("site", ""))
    nk = nap.name_key(business.get("name", ""))

    def names(s: str) -> bool:
        return bool((dom and dom in s.lower()) or (nk and len(nk) >= 6 and nk in nap.name_key(s)))
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or not names(line):
            continue
        if LIST_LINE.match(line) or len(line) <= 300:
            out.append(line)
            continue
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", line) if s.strip()]
        for i, s in enumerate(sents):
            if names(s):
                nxt = sents[i + 1] if i + 1 < len(sents) and POINTS_BACK.match(sents[i + 1]) else ""
                out.append((s + " " + nxt).strip())
    return out


def _our_places(profile: dict) -> tuple[list[str], str, str, str]:
    b = profile.get("business") or {}
    area = profile.get("service_area") or {}
    city = str((b.get("address") or {}).get("city") or "").strip()
    st = str(area.get("state") or (b.get("address") or {}).get("state") or "").strip().upper()
    places = [city] + [str(c) for c in area.get("cities") or []] + [str(c) for c in area.get("neighborhoods") or []]
    for c in area.get("counties") or []:
        c = str(c or "").strip()
        places += [c, c if c.lower().endswith(" county") else c + " County"]
    return [p.lower() for p in places if p.strip()], city, st, STATE_NAMES.get(st, st)


def fact_check(text: str, profile: dict, *, brief_facts=None) -> list[dict]:
    """What an answer that names us gets wrong about us, each {"fact", "said", "why"} with the answer's own words:
    a phone that is not ours (the profile's phone, its tracking numbers and any phone in the brief's facts are
    ours), a place in another state or a base outside the places we serve, and what we do (a realtor, an agent,
    a lender, or listing houses is wrong; a sentence that says we are NOT one is fine)."""
    b = profile.get("business") or {}
    ours = {nap.phone_digits(str(b.get("phone") or ""))}
    ours |= {nap.phone_digits(str(k)) for k in (profile.get("tracking_numbers") or {})}
    for f in brief_facts or []:
        ours |= {nap.phone_digits(m.group(0)) for m in PHONE_RX.finditer(str(f or ""))}
    ours.discard("")
    places, city, st, state_name = _our_places(profile)
    out: list[dict] = []

    def add(fact: str, said: str, why: str) -> None:
        if not any(x["fact"] == fact and x["why"] == why for x in out):
            out.append({"fact": fact, "said": " ".join(said.split())[:220], "why": why})
    for ctx in _about_us(text, b):
        for m in PHONE_RX.finditer(ctx):
            d = nap.phone_digits(m.group(0))
            if d and ours and d not in ours:
                add("phone", ctx, "the phone it gives, %s, is not ours, %s" % (
                    nap.pretty_phone(d), nap.pretty_phone(sorted(ours)[0])))
        for m in BASED_RX.finditer(ctx):
            place = m.group(1).strip(" .,").lower()
            fine = any(p in place or place in p for p in places) or (state_name and state_name.lower() in place)
            if place and not fine:
                add("place", ctx, "it says we are based in %s; we are in %s" % (
                    m.group(1).strip(" .,"), city or ", ".join(places[:2]) or "our own service area"))
        for m in CITY_ST_RX.finditer(ctx):
            s2 = m.group(2)
            abbr = s2.upper() if len(s2) == 2 else STATE_ABBR.get(s2.lower(), "")
            if st and abbr and abbr != st:
                add("place", ctx, "it puts us in %s, %s, another state" % (m.group(1), s2))
        for m in ROLE_RX.finditer(ctx):
            before, after = ctx[max(0, m.start() - 40): m.start()], ctx[m.end(): m.end() + 16]
            if NEGATION_RX.search(before) or re.match(r"\s*(?:fees?|commissions?)\b", after, re.I):
                continue
            role = m.group(0).lower()
            why = ("it says we list houses; we buy them ourselves" if role.startswith(("list", "will list"))
                   else "it calls us %s; we buy houses ourselves" % (("an " if role[0] in "aeiou" else "a ") + role))
            add("what we do", ctx, why)
    return out


# ---------------------------------------------------------------------- gaps and cited pages
def content_gaps(rows: list[dict]) -> list[dict]:
    """Each question that no engine named us in (with at least one answer back): {"question", "engines",
    "cited", "avatar"}, the shape the content plan reads (history.add_draft("content_gap", ...))."""
    by: dict[str, dict] = {}
    for r in rows or []:
        if "named" not in r:
            continue
        g = by.setdefault(r["prompt"], {"question": r["prompt"], "avatar": r.get("avatar") or "general",
                                        "engines": [], "named": False, "cited": Counter()})
        label = engine_label(r["model"])
        if label not in g["engines"]:
            g["engines"].append(label)
        g["named"] = g["named"] or bool(r["named"])
        for u in r.get("cited") or []:
            g["cited"][u] += 1
    return [{"question": g["question"], "engines": g["engines"], "cited": [u for u, _n in g["cited"].most_common(5)],
             "avatar": g["avatar"]} for g in by.values() if not g["named"]]


def draft_content_gaps(gaps: list[dict], hist) -> tuple[int, int]:
    """Hand each gap to the content plan: hist.add_draft("content_gap", subject=<the question>, body={"question",
    "engines", "cited", "avatar"}), at most one open draft per question. hist is inbound.history, passed in (this
    module imports no SiftStack module). Returns (drafts made, questions already open)."""
    open_q = {str(d.get("subject") or "").strip().lower()
              for d in hist.drafts("content_gap", status="draft", limit=1000)}
    made = kept = 0
    for g in gaps or []:
        q = " ".join(str(g.get("question") or "").split())
        if not q:
            continue
        if q[:200].lower() in open_q:
            kept += 1
            continue
        hist.add_draft("content_gap", subject=q[:200], body={"question": q, "engines": list(g.get("engines") or []),
                                                             "cited": list(g.get("cited") or [])[:5],
                                                             "avatar": g.get("avatar") or "general"})
        open_q.add(q[:200].lower())
        made += 1
    return made, kept


def cited_pages(rows: list[dict], limit: int = 40) -> list[dict]:
    """Every page the answers cite that is not ours, by URL: {"url", "count", "prompts", "avatars", "engines"},
    most cited first (the link prospects read these as pages AI answers lean on)."""
    by: dict[str, dict] = {}
    for r in rows or []:
        if "named" not in r:
            continue
        for u in r.get("cited") or []:
            e = by.setdefault(u, {"url": u, "count": 0, "prompts": [], "avatars": [], "engines": []})
            e["count"] += 1
            for key, val in (("prompts", r["prompt"]), ("avatars", r.get("avatar") or "general"),
                             ("engines", engine_label(r["model"]))):
                if val not in e[key]:
                    e[key].append(val)
    return sorted(by.values(), key=lambda e: (-e["count"], e["url"]))[:limit]


def summarize(rows: list[dict], business: dict) -> dict:
    done = [r for r in rows if "named" in r]
    named = sum(1 for r in done if r["named"])
    own = nap.domain(business.get("site", ""))
    domains = Counter(d for r in done for d in r.get("domains", []) if d != own)
    comps = Counter(c for r in done for c in r.get("competitors", []))
    by_prompt, by_engine = {}, {}
    for r in done:
        a, b = by_prompt.get(r["prompt"], (0, 0))
        by_prompt[r["prompt"]] = (a + (1 if r["named"] else 0), b + 1)
        a, b = by_engine.get(r["model"], (0, 0))
        by_engine[r["model"]] = (a + (1 if r["named"] else 0), b + 1)
    share = round(100.0 * named / len(done), 1) if done else 0.0
    verdict = ("healthy" if share >= 50 else "visible sometimes" if share >= 10 else "a warning: rarely named") if done else "no answers"
    findings = [dict(f, engine=engine_label(r["model"]), prompt=r["prompt"])
                for r in done for f in r.get("findings") or []]
    return {"answers": len(done), "named": named, "share": share, "verdict": verdict,
            "top_sources": domains.most_common(10), "competitors": comps.most_common(8),
            "by_prompt": {k: "%d of %d" % v for k, v in by_prompt.items()},
            "by_engine": {engine_label(k): "%d of %d" % v for k, v in by_engine.items()},
            "errors": sum(1 for r in rows if "error" in r),
            "linked": sum(1 for r in done if r.get("linked")),
            "unlinked": sum(1 for r in done if r["named"] and not r.get("linked")),
            "findings": findings[:12], "gaps": content_gaps(rows), "cited_pages": cited_pages(rows),
            "questions": len(by_prompt)}


def engine_label(engine: str) -> str:
    if engine == GOOGLE_AI_MODE:
        return "Google AI Mode"
    return engine.split("/")[-1].replace(":online", "") + " with web search"


def lines(result: dict) -> list[str]:
    s = result["summary"]
    out = ["Named in %d of %d AI answers (%.0f%%): %s" % (s["named"], s["answers"], s["share"], s["verdict"])]
    if s["answers"] and "linked" in s:
        out.append("Linked to our site in %d of %d answers; named without a link in %d." % (
            s["linked"], s["answers"], s.get("unlinked", 0)))
    if len(s.get("by_engine") or {}) > 1:
        out.append("By engine: %s" % ", ".join("%s %s" % kv for kv in s["by_engine"].items()))
    for f in (s.get("findings") or [])[:3]:
        out.append('Wrong about us (%s, %s): %s said "%s"' % (f["fact"], f["why"], f.get("engine", ""), f["said"]))
    for p, v in s["by_prompt"].items():
        out.append("%s: %s" % (p, v))
    if s.get("gaps"):
        out.append("%d of %d questions name us in no answer; each is a content gap for the content plan." % (
            len(s["gaps"]), s.get("questions") or len(s["by_prompt"])))
    if s["top_sources"]:
        out.append("Most cited sources (citation targets): %s" % ", ".join("%s (%d)" % kv for kv in s["top_sources"][:6]))
    if s.get("cited_pages"):
        out.append("%d pages the answers cite are kept for the link prospects (the most cited: %s)." % (
            len(s["cited_pages"]), s["cited_pages"][0]["url"]))
    if s["competitors"]:
        out.append("Named instead: %s" % ", ".join("%s (%d)" % kv for kv in s["competitors"][:5]))
    if result.get("stopped"):
        out.append("Stopped early: %s" % result["stopped"])
    return out
