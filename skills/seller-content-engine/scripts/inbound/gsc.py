"""Search Console for the inbound team: what people searched before they reached the site, which
pages they landed on, and where a small push would move a query onto page one.

Needs the inbound Google sign-in (googleapi.Google, scope webmasters.readonly) and the property in
INBOUND_GSC_SITE or the profile's business.gsc_site: "sc-domain:example.com" for a domain property,
or "https://www.example.com/" for a URL-prefix property.

The analyses are plain functions over the rows, so they are tested without a network:
- striking_distance: queries sitting in positions 8 to 20 with real impressions (one good page update
  from page one).
- local_intent: queries that name a place in the service area or say "near me".
- cannibalized: queries where two or more of the site's pages split the impressions.
- movers: the biggest changes in clicks and position between two periods.

Added in round 4 (2026-12-07), beside the functions above:
- cannibal_decisions: each search two or three pages split, turned into a decision (pick one and link, merge,
  make them different, or leave) with a confidence; a sure one says what to do, an unsure one goes to a person
  with the evidence. Rules, no model.
- inspect: Google's URL Inspection API for one page (indexed or not, why, the canonical Google chose, the last
  crawl, rich results). Free; Google allows 2,000 a day per property.
- normalize_rows: a Search Console CSV export (query and page together) in the rows' own shape.
"""
from __future__ import annotations

import os
import re
from collections import defaultdict
from datetime import date, timedelta
from urllib.parse import quote, urlparse

API = "https://searchconsole.googleapis.com/webmasters/v3/sites/%s/searchAnalytics/query"
INSPECT_API = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"


def site_of(profile: dict) -> str:
    return (os.environ.get("INBOUND_GSC_SITE") or (profile.get("business") or {}).get("gsc_site") or "").strip()


def window(days: int = 28, lag: int = 3, end: date | None = None) -> tuple[str, str]:
    """Search Console data settles about three days late, so a window ends lag days ago."""
    e = (end or date.today()) - timedelta(days=lag)
    return (e - timedelta(days=days - 1)).isoformat(), e.isoformat()


def query(google, site: str, start: str, end: str, dimensions=("query",), row_limit: int = 25000,
          filters: list[dict] | None = None, search_type: str = "web") -> list[dict]:
    """Every row for the window, paged. Each row: keys (per dimension), clicks, impressions, ctr, position."""
    out, start_row = [], 0
    while True:
        body = {"startDate": start, "endDate": end, "dimensions": list(dimensions), "rowLimit": min(row_limit, 25000),
                "startRow": start_row, "type": search_type}
        if filters:
            body["dimensionFilterGroups"] = [{"filters": filters}]
        r = google.request("POST", API % quote(site, safe=""), json=body)
        if r.status_code != 200:
            raise RuntimeError("Search Console answered HTTP %s: %s" % (r.status_code, r.text[:200]))
        rows = r.json().get("rows") or []
        for row in rows:
            d = dict(zip(dimensions, row.get("keys") or []))
            d.update(clicks=row.get("clicks", 0), impressions=row.get("impressions", 0),
                     ctr=round(row.get("ctr", 0) * 100, 2), position=round(row.get("position", 0), 1))
            out.append(d)
        if len(rows) < body["rowLimit"] or len(out) >= row_limit:
            return out
        start_row += len(rows)


def striking_distance(rows: list[dict], lo: float = 8.0, hi: float = 20.0, min_impressions: int = 20) -> list[dict]:
    hits = [r for r in rows if lo <= r.get("position", 0) <= hi and r.get("impressions", 0) >= min_impressions]
    return sorted(hits, key=lambda r: -r["impressions"])


def local_intent(rows: list[dict], places: list[str]) -> list[dict]:
    rx = re.compile(r"\b(near me|%s)\b" % "|".join(re.escape(p.lower()) for p in places if p) if places else r"\bnear me\b")
    return [r for r in rows if rx.search(str(r.get("query", "")).lower())]


def cannibalized(rows: list[dict], min_share: float = 0.2) -> list[dict]:
    """Rows need dimensions (query, page). A query is split when its second page holds min_share of
    the impressions or more."""
    by_q = defaultdict(list)
    for r in rows:
        if r.get("query") and r.get("page"):
            by_q[r["query"]].append(r)
    out = []
    for q, rs in by_q.items():
        if len(rs) < 2:
            continue
        rs.sort(key=lambda r: -r["impressions"])
        total = sum(r["impressions"] for r in rs) or 1
        if rs[1]["impressions"] / total >= min_share:
            out.append({"query": q, "pages": [(r["page"], r["impressions"], r["position"]) for r in rs[:4]],
                        "impressions": total})
    return sorted(out, key=lambda d: -d["impressions"])


def movers(cur: list[dict], prev: list[dict], key: str = "query", top: int = 10) -> dict:
    a = {r[key]: r for r in prev if r.get(key)}
    b = {r[key]: r for r in cur if r.get(key)}
    rows = []
    for k in set(a) | set(b):
        x, y = a.get(k, {}), b.get(k, {})
        rows.append({key: k, "clicks": y.get("clicks", 0), "clicks_change": y.get("clicks", 0) - x.get("clicks", 0),
                     "position": y.get("position"), "position_was": x.get("position"),
                     "impressions": y.get("impressions", 0)})
    gained = sorted([r for r in rows if r["clicks_change"] > 0], key=lambda r: -r["clicks_change"])[:top]
    lost = sorted([r for r in rows if r["clicks_change"] < 0], key=lambda r: r["clicks_change"])[:top]
    new = sorted([r for r in rows if r[key] not in a and r["impressions"]], key=lambda r: -r["impressions"])[:top]
    return {"gained": gained, "lost": lost, "new": new}


def totals(rows: list[dict]) -> dict:
    clicks = sum(r.get("clicks", 0) for r in rows)
    imps = sum(r.get("impressions", 0) for r in rows)
    pos = (sum(r.get("position", 0) * r.get("impressions", 0) for r in rows) / imps) if imps else None
    return {"clicks": clicks, "impressions": imps, "ctr": round(100.0 * clicks / imps, 2) if imps else 0.0,
            "position": round(pos, 1) if pos else None, "queries": len(rows)}


# ---------------------------------------------------------------------- split searches as decisions (round 4)
MIN_PAGE_IMPR = 3       # a page counts for a search only with 3 or more impressions on it (round 4 research)
MIN_QUERY_IMPR = 15     # a search counts with 15 or more impressions across those pages (round 4 research)
MAX_PAGES = 3           # the three pages with the most impressions for each search (round 4 research)
SURE = 0.70             # below 0.70 a person decides, with the evidence; a fix is said only at 0.70 or more
SPLIT = 0.60            # pages a searcher would be as happy on, at 0.60 or more, are splitting the search
LEAVE_POSITION = 5.0    # both pages in the top 5 is two results on page one: leave them (TASK_I round 4)
PICK_MARGIN = 0.30      # one page fits the search this much better than the next: it should own it
MERGE_OVERLAP = 0.5     # two pages of one kind whose titles and H1s share half their words cover one topic
MERGE_SURE = 0.80       # a merge ends in a redirect, which is hard to undo, so it is said as sure only from 0.80
QUESTION_RX = re.compile(r"^(how|what|why|when|where|who|which|can|should|do|does|is|are|will|would|could)\b|\bhow to\b")
# How well each kind of page answers each kind of search (0 to 1), the rule the decisions read.
FIT = {
    "question": {"post": 1.0, "situation": 0.6, "service": 0.35, "area": 0.3, "home": 0.25, "other": 0.3, "about": 0.1,
                 "contact": 0.05},
    "situation": {"situation": 1.0, "post": 0.6, "service": 0.5, "area": 0.4, "home": 0.4, "other": 0.2, "about": 0.1,
                  "contact": 0.05},
    "local": {"area": 0.9, "home": 0.85, "service": 0.75, "situation": 0.5, "post": 0.3, "other": 0.2, "about": 0.15,
              "contact": 0.1},
    "money": {"service": 1.0, "home": 0.9, "area": 0.6, "situation": 0.5, "post": 0.25, "other": 0.2, "about": 0.15,
              "contact": 0.1},
    "brand": {"home": 1.0, "about": 0.8, "contact": 0.7, "service": 0.4, "area": 0.3, "situation": 0.3, "post": 0.2,
              "other": 0.2},
}
TYPE_WORDS = {"home": "home page", "service": "service page", "area": "area page", "situation": "situation page",
              "post": "post", "about": "about page", "contact": "contact page", "other": "page"}


def _onpage():
    try:
        from . import onpage
        return onpage
    except ImportError:
        return None


def _words(text: str) -> set[str]:
    stop = {"a", "an", "and", "the", "of", "in", "for", "to", "my", "your", "our", "we", "with", "is", "on", "at", "or"}
    out = set()
    for w in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if w in stop or len(w) < 2:
            continue
        out.add(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def _path(url: str) -> str:
    return urlparse(url or "").path or "/"


def _key(url: str) -> str:
    op = _onpage()
    if op is not None:
        return op.url_key(url)
    u = urlparse(url or "")
    return u.netloc.lower().removeprefix("www.") + ((u.path or "/").rstrip("/").lower() or "/")


def _places(profile: dict | None) -> list[str]:
    op = _onpage()
    if op is not None:
        return op.places(profile)
    a = (profile or {}).get("service_area") or {}
    return [str(x) for x in list(a.get("cities") or []) + list(a.get("counties") or []) + list(a.get("neighborhoods") or []) if x]


def _intent(query: str, profile: dict | None) -> str:
    q = (query or "").lower()
    name = str(((profile or {}).get("business") or {}).get("name") or "")
    if name and _words(name) and _words(name) <= _words(q):
        return "brand"
    if QUESTION_RX.search(q):
        return "question"
    op = _onpage()
    if op is not None:
        norm = op._norm(q)
        if op._has_term(norm, op.SITUATION_TERMS) or any(op.holds(norm, s, max_gap=2) for s in op.situation_seeds()):
            return "situation"
    if re.search(r"\bnear me\b", q) or any(re.search(r"\b%s\b" % re.escape(p.lower()), q) for p in _places(profile)):
        return "local"
    return "money"


def _classify(url: str, page: dict | None, profile: dict | None) -> tuple[str, float]:
    op = _onpage()
    if op is None:
        path = _path(url).rstrip("/")
        if not path:
            return "home", 1.0
        if re.search(r"/(blog|news|articles?|posts?|guides?)/", path + "/"):
            return "post", 0.9
        return "other", 0.3
    c = op.classify(page or {"url": url}, profile)
    return c["type"], float(c["confidence"])


def _holds(page: dict | None, query: str) -> bool:
    op = _onpage()
    if op is None or not page:
        return False
    return any(op.holds(x, query) for x in [op.title_of(page)] + op.h1s_of(page)[:1] if x)


def _place_in(query: str, profile: dict | None) -> str:
    q = (query or "").lower()
    return next((p for p in sorted(_places(profile), key=len, reverse=True) if re.search(r"\b%s\b" % re.escape(p.lower()), q)), "")


def cannibal_decisions(rows: list[dict], pages: list[dict] | None = None, *, profile: dict | None = None) -> list[dict]:
    """Each search two or three of the site's pages split, as a decision. rows need query and page (the
    ("query", "page") dimensions); pages, when given, are the site's crawled pages, so each page's kind and
    words come from the page itself rather than its address.

    Only pages with MIN_PAGE_IMPR impressions count, a search needs MIN_QUERY_IMPR across them, and the top
    MAX_PAGES are compared. The decision, by rule:
      leave               the two leading pages both rank in the top 5 (two results on page one), or a search
                          for the business's own name
      merge               two pages of one kind cover one topic (their titles and H1s share half their words):
                          the weaker is redirected into the stronger after its unique sections move
      pick one and link   one page fits the search clearly better: the other links to it with the search's words
      make them different the pages are different kinds, each a fair fit: retitle each around its own keyword
    Each carries a confidence; under SURE (MERGE_SURE for a merge) a person decides, with the evidence, and no
    fix is said. same_intent at SPLIT or more marks the search as splitting. Impressions and positions are only
    ever read here, by rule; nothing is asked of a model."""
    by_page = {_key(p.get("url") or ""): p for p in pages or [] if isinstance(p, dict) and p.get("url")}
    by_q: dict[str, list[dict]] = defaultdict(list)
    for r in rows or []:
        q, pg = str(r.get("query") or "").strip(), str(r.get("page") or "").strip()
        if q and pg and float(r.get("impressions") or 0) >= MIN_PAGE_IMPR:
            by_q[q].append(r)
    out = []
    for q, rs in by_q.items():
        rs = sorted(rs, key=lambda r: (-float(r.get("impressions") or 0), str(r.get("page"))))[:MAX_PAGES]
        total = sum(float(r.get("impressions") or 0) for r in rs)
        if len(rs) < 2 or total < MIN_QUERY_IMPR:
            continue
        intent = _intent(q, profile)
        place = _place_in(q, profile)
        info = []
        for r in rs:
            url = str(r["page"])
            page = by_page.get(_key(url))
            t, tc = _classify(url, page, profile)
            fit = FIT[intent].get(t, 0.2)
            if t == "area" and intent == "local" and place:
                here = " ".join([_path(url).replace("-", " ")] + ([str(page.get("title") or "")] +
                                                                    list(page.get("h1") or [])[:1] if page else []))
                fit = 1.0 if re.search(r"\b%s\b" % re.escape(place.lower()), here.lower()) else 0.6
            if _holds(page, q):
                fit += 0.2
            words = _words(" ".join([str((page or {}).get("title") or ""), " ".join((page or {}).get("h1") or [])[:200]])
                           if page else _path(url).replace("-", " ").replace("/", " "))
            info.append({"url": url, "path": _path(url), "impressions": int(float(r.get("impressions") or 0)),
                         "clicks": int(float(r.get("clicks") or 0)), "position": round(float(r.get("position") or 0), 1),
                         "share": round(float(r.get("impressions") or 0) / total, 2), "type": t,
                         "type_confidence": round(tc, 2), "fit": round(fit, 2), "_words": words})
        a, b = info[0], info[1]
        best = sorted(info, key=lambda x: (-x["fit"], -x["impressions"]))
        margin = round(best[0]["fit"] - best[1]["fit"], 2)
        overlap = (len(a["_words"] & b["_words"]) / float(len(a["_words"] | b["_words"]))) if (a["_words"] | b["_words"]) else 0.0
        same_intent = round(max(0.0, min(1.0, (1.0 - margin) * (0.6 + 0.4 * overlap))), 2)
        tcs = min(x["type_confidence"] for x in info)
        owner, sure_line = "", SURE
        if intent == "brand":
            decision, conf = "leave", 0.8
        elif a["position"] and b["position"] and a["position"] <= LEAVE_POSITION and b["position"] <= LEAVE_POSITION:
            decision, conf = "leave", 0.85
        elif a["type"] == b["type"] and overlap >= MERGE_OVERLAP:
            decision, sure_line = "merge", MERGE_SURE
            owner = (a if (a["clicks"], a["impressions"]) >= (b["clicks"], b["impressions"]) else b)["url"]
            conf = min(a["type_confidence"], b["type_confidence"]) * (0.4 + 0.6 * overlap)
        elif margin >= PICK_MARGIN:
            decision, owner = "pick one and link", best[0]["url"]
            conf = min(0.95, tcs * (0.55 + 0.75 * min(margin, 0.6)) + (0.05 if owner == a["url"] else 0.0))
        else:
            decision, conf = "make them different", tcs * 0.75
        conf = round(conf, 2)
        sure = conf >= sure_line
        for x in info:
            x.pop("_words", None)
        evidence = "; ".join("%s %d%% at position %s (%s)" % (x["path"], round(100 * x["share"]), x["position"],
                                                              TYPE_WORDS.get(x["type"], x["type"])) for x in info)
        evidence = "%s of %d impressions" % (evidence, int(total))
        out.append({"query": q, "impressions": int(total), "clicks": sum(x["clicks"] for x in info), "pages": info,
                    "google_page": a["url"], "intent": intent, "decision": decision, "owner": owner,
                    "confidence": conf, "same_intent": same_intent, "splitting": same_intent >= SPLIT, "sure": sure,
                    "fix": _fix_text(decision, q, info, owner) if sure else "", "evidence": evidence})
    return sorted(out, key=lambda d: (-d["impressions"], d["query"]))


def _fix_text(decision: str, query: str, info: list[dict], owner: str) -> str:
    own = _path(owner) if owner else ""
    rest = [x["path"] for x in info if x["url"] != owner]
    if decision == "leave":
        return "leave both: two of your pages show on page one for it"
    if decision == "merge":
        weak = rest[0] if rest else ""
        return ("merge %s into %s: move any section only %s has into %s, then redirect %s to %s (check both first; a "
                "redirect is hard to undo)" % (weak, own, weak, own, weak, own))
    if decision == "pick one and link":
        return ("make %s the page for it: link to %s from %s with the words '%s', and keep %s on its own topic" % (
            own, own, " and ".join(rest), query, " and ".join(rest)))
    a, b = info[0], info[1]
    return ("make them different: give %s and %s each its own main keyword in the title and H1, so one of them owns "
            "'%s'" % (a["path"], b["path"], query))


def decision_rows(decisions: list[dict]) -> list[dict]:
    """One CSV row a split search."""
    return [{"query": d["query"], "impressions": d["impressions"], "decision": d["decision"],
             "confidence": d["confidence"], "who decides": "do this" if d["sure"] else "a person decides",
             "splitting": "yes" if d["splitting"] else "no", "owner": d["owner"], "fix": d["fix"],
             "evidence": d["evidence"]} for d in decisions]


DECISION_FIELDS = ["query", "impressions", "decision", "confidence", "who decides", "splitting", "owner", "fix", "evidence"]


# ---------------------------------------------------------------------- URL Inspection (round 4)
def _clean_text(s) -> str:
    """Google's wording as we repeat it: one line, plain hyphens for its dashes."""
    t = re.sub(r"\s+", " ", str(s or "")).strip()
    return t.replace(chr(0x2013), "-").replace(chr(0x2014), "-")


def inspect(google, site: str, url: str) -> dict:
    """Google's view of one page through the URL Inspection API: {url, verdict, coverage, indexing, robots,
    last_crawl, page_fetch, google_canonical, user_canonical, rich_results: {verdict, types, issues}, link}. site
    is the Search Console property (sc-domain:... or a URL prefix) the page belongs to. Any failure comes back as
    {url, error}, never an exception that stops a run. Free; Google allows 2,000 a day per property."""
    body = {"inspectionUrl": url, "siteUrl": site, "languageCode": "en-US"}
    try:
        r = google.request("POST", INSPECT_API, json=body)
    except Exception as exc:  # noqa: BLE001  (a refused sign-in, the network, Google down)
        return {"url": url, "error": "URL Inspection could not be read (%s)" % _clean_text(str(exc))[:160]}
    status = int(getattr(r, "status_code", 0) or 0)
    if status != 200:
        return {"url": url, "error": "URL Inspection answered HTTP %s: %s" % (status, _clean_text(getattr(r, "text", ""))[:160])}
    try:
        data = r.json() or {}
    except Exception:  # noqa: BLE001
        return {"url": url, "error": "URL Inspection's answer did not read as JSON"}
    res = data.get("inspectionResult") or {}
    idx = res.get("indexStatusResult") or {}
    rich = res.get("richResultsResult") or {}
    types, issues = [], []
    for item in rich.get("detectedItems") or []:
        t = _clean_text(item.get("richResultType"))
        if t:
            types.append(t)
        for it in item.get("items") or []:
            for iss in it.get("issues") or []:
                msg = _clean_text(iss.get("issueMessage"))
                if msg and msg not in issues:
                    issues.append(msg)
    return {"url": url, "verdict": _clean_text(idx.get("verdict")), "coverage": _clean_text(idx.get("coverageState")),
            "indexing": _clean_text(idx.get("indexingState")), "robots": _clean_text(idx.get("robotsTxtState")),
            "last_crawl": _clean_text(idx.get("lastCrawlTime")), "page_fetch": _clean_text(idx.get("pageFetchState")),
            "google_canonical": _clean_text(idx.get("googleCanonical")), "user_canonical": _clean_text(idx.get("userCanonical")),
            "rich_results": {"verdict": _clean_text(rich.get("verdict")), "types": types[:8], "issues": issues[:8]},
            "link": _clean_text(res.get("inspectionResultLink"))}


def inspect_line(res: dict) -> str:
    """URL Inspection's answer in one sentence."""
    if res.get("error"):
        return "Google's index status was not read: %s." % res["error"]
    bits = [res.get("coverage") or res.get("verdict") or "no status"]
    if res.get("last_crawl"):
        bits.append("last crawled %s" % res["last_crawl"][:10])
    gc, uc = res.get("google_canonical") or "", res.get("user_canonical") or ""
    if gc and uc and _key(gc) != _key(uc):
        bits.append("Google chose %s as the canonical" % gc)
    return "Google: %s." % ", ".join(bits)


# ---------------------------------------------------------------------- a Search Console export (round 4)
HEADERS = {"query": "query", "queries": "query", "top queries": "query", "search query": "query", "keyword": "query",
           "page": "page", "pages": "page", "top pages": "page", "landing page": "page", "url": "page", "address": "page",
           "clicks": "clicks", "url clicks": "clicks", "impressions": "impressions", "impr": "impressions",
           "impr.": "impressions", "ctr": "ctr", "url ctr": "ctr", "position": "position", "average position": "position",
           "avg. position": "position", "avg position": "position"}


def _num(v) -> float:
    try:
        return float(str(v if v is not None else 0).replace(",", "").replace("%", "").strip() or 0)
    except ValueError:
        return 0.0


def normalize_rows(raw_rows) -> tuple[list[dict], list[str]]:
    """(rows, problems): CSV rows (csv.DictReader's dicts) read into {query, page, clicks, impressions, ctr,
    position}. Search Console's own Performance export keeps queries and pages in separate files, so it cannot show
    two pages splitting one search: the file must hold both columns (the API, Looker Studio or a Sheets add-on
    export them together), and a file without a page column says so in problems."""
    out, cols = [], set()
    for r in raw_rows or []:
        d = {}
        for k, v in (r or {}).items():
            key = HEADERS.get(str(k or "").strip().lower())
            if key:
                d[key] = (str(v or "")).strip()
                cols.add(key)
        if not d.get("query"):
            continue
        out.append({"query": d["query"], "page": d.get("page", ""), "clicks": _num(d.get("clicks")),
                    "impressions": _num(d.get("impressions")), "ctr": _num(d.get("ctr")), "position": _num(d.get("position"))})
    problems = []
    if "query" not in cols:
        problems.append("the file has no query column (Search Console calls it Query or Top queries)")
    if "page" not in cols:
        problems.append("the file has no page column: export query and page together (the Search Console API, "
                        "Looker Studio or a Sheets add-on), because a plain Queries.csv cannot show two pages splitting "
                        "one search")
    if "impressions" not in cols:
        problems.append("the file has no impressions column")
    return out, problems
