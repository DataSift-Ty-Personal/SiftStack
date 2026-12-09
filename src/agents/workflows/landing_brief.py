"""landing_brief: a seller landing page checked, or a new one planned (Nova's workflow).

  * A URL: the page is read once (a plain GET, the site audit's user agent), PageSpeed is asked for its
    mobile scores (free; INBOUND_PAGESPEED=off skips it), and inbound.landing.score holds it to the seller
    page rubric: outcome and certainty, local proof, time to close, effort removed, headline and message
    match (against the ad's words when the ask quotes them), what we cover, honest comparison and risk, the
    form and its button, voice and compliance. The fixes come in order of the points they cost.
  * A topic ("sell an inherited house in Knox County"): inbound.landing.brief plans the page from the
    business profile: three headline drafts, the sections in order, the form (address first, four
    required fields or fewer, the consent words beside the phone field for counsel, the hidden fields that
    keep the ad's click id and the avatar parameter, and the capture snippet), the FAQ sellers ask before
    they call, and the structured data. A topic that names a seller avatar (or carries a=<id>, or the avatar
    input) plans that avatar's page: it opens with what the avatar's ad says first, so the page and the ad
    match.

Read only and free: nothing is published, and the page itself is never changed from here.
"""
from __future__ import annotations

import json
import os
import re

from .. import config, slack, store

FETCH = None            # tests set a fake: FETCH(url) -> (status, html, final url)
PAGESPEED = None        # tests set a fake: PAGESPEED(url) -> a pagespeed.digest result
NAME = "landing_brief"
MAX_HTML = 2_000_000
URL_RX = re.compile(r"^(https?://)?([a-z0-9-]+\.)+[a-z]{2,}(/\S*)?$", re.I)
QUOTED = re.compile(r"[\"']([^\"']{8,200})[\"']")


def _folder(task: dict):
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def is_url(text: str) -> bool:
    t = str(text or "").strip()
    return bool(t) and " " not in t and bool(URL_RX.match(t))


def _fetch(url: str) -> tuple[int, str, str]:
    if FETCH is not None:
        return FETCH(url)
    import requests
    from inbound import siteaudit
    try:
        r = requests.get(url, headers={"User-Agent": siteaudit.UA}, timeout=20, allow_redirects=True)
    except requests.RequestException as exc:
        return 0, "", "unreachable: %s" % str(exc)[:100]
    if "html" not in (r.headers.get("content-type") or "").lower():
        return r.status_code, "", r.url
    return r.status_code, r.text[:MAX_HTML], r.url


def _pagespeed(url: str) -> dict | None:
    if (os.environ.get("INBOUND_PAGESPEED") or "on").strip().lower() == "off":
        return None
    try:
        if PAGESPEED is not None:
            return PAGESPEED(url)
        from inbound import pagespeed
        return pagespeed.run(url, "mobile")
    except Exception as exc:  # noqa: BLE001  (PageSpeed down or slow: the page is still scored, speed unknown)
        return {"url": url, "error": str(exc)[:120]}


def _avatar_name(aid: str) -> str:
    if not aid:
        return ""
    try:
        from inbound import avatars
        return avatars.name_of(aid)
    except ImportError:
        return aid


def _slug(text: str) -> str:
    return "_".join(p for p in re.sub(r"[^A-Za-z0-9]+", " ", str(text)).split() if p)[:60] or "page"


def run(task: dict) -> dict:
    from inbound import landing, profile as prof_mod
    p = store.payload_of(task)
    inputs = p.get("inputs") or {}
    details = str(p.get("details") or "")
    page = str(inputs.get("page") or "").strip() or details.strip()
    folder = _folder(task)
    if not page:
        return {"ok": False, "problem": "give a page's address to check, or a topic for a new page", "run_dir": str(folder)}
    prof = prof_mod.load()
    facts = (prof or {}).get("facts") or None
    if is_url(page):
        url = page if "://" in page else "https://" + page
        status, html, final = _fetch(url)
        problem = ("could not reach the page (%s)" % final if not status else
                   "the page answered HTTP %s" % status if status >= 400 else
                   "the address is not a web page" if not html else "")
        if problem:
            return {"ok": False, "mode": "score", "url": url, "run_dir": str(folder), "problem": problem}
        ps = _pagespeed(final or url)
        quoted = QUOTED.search(details)
        res = landing.score(html, final or url, prof, ad_text=quoted.group(1) if quoted else "", pagespeed=ps, facts=facts)
        stem = "Landing_Score_%s" % _slug(final or url)
        (folder / "files" / ("%s.md" % stem)).write_text(landing.score_markdown(res), encoding="utf-8")
        (folder / "files" / ("%s.json" % stem)).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
        return {"ok": True, "mode": "score", "url": final or url, "total": res["total"], "verdict": res["verdict"],
                "failed": res["failed"], "fixes": res["fixes"], "open_questions": res["open_questions"],
                "dimensions": [{"label": d["label"], "points": d["points"], "max": d["max"]} for d in res["dimensions"]],
                "pagespeed": (ps or {}).get("error") or ("mobile %s" % ((ps or {}).get("scores") or {}).get("performance")
                                                          if ps else "skipped"),
                "no_profile": not bool(prof), "files": ["%s.md" % stem, "%s.json" % stem], "run_dir": str(folder)}
    keyword = (QUOTED.search(details).group(1) if QUOTED.search(details) else "")
    b = landing.brief(page, prof, keyword=keyword, facts=facts, avatar=str(inputs.get("avatar") or ""))
    stem = "Landing_Brief_%s" % _slug(page)
    (folder / "files" / ("%s.md" % stem)).write_text(landing.brief_markdown(b), encoding="utf-8")
    (folder / "files" / ("%s_schema.json" % stem)).write_text(json.dumps(b["schema"], indent=1), encoding="utf-8")
    return {"ok": True, "mode": "brief", "topic": page, "market": b["market"], "headlines": [h["text"] for h in b["headlines"]],
            "subhead": b["subhead"], "placeholders": b["placeholders"], "blocks": b["blocks"], "checks": b["checks"],
            "avatar": b.get("avatar") or "", "avatar_name": _avatar_name(b.get("avatar") or ""),
            "callout": b.get("callout") or "", "snippet": bool((b.get("form") or {}).get("snippet")),
            "no_profile": not bool(prof), "files": ["%s.md" % stem, "%s_schema.json" % stem], "run_dir": str(folder)}


def render(task: dict, r: dict) -> str:
    if not r.get("ok"):
        return "Landing page: %s." % (r.get("problem") or "nothing to do")
    links = [(n, slack.file_url(task["id"], n)) for n in r.get("files") or []]
    shown = "; ".join(("%s: %s" % (n, u)) if u else n for n, u in links)
    if r.get("mode") == "score":
        lines = ["Landing page %s: %d of 100, %s." % (r["url"], r["total"], r["verdict"])]
        weakest = sorted(r.get("dimensions") or [], key=lambda d: d["points"] - d["max"])[:3]
        if weakest:
            lines.append("Weakest: %s." % ", ".join("%s %g of %d" % (d["label"], d["points"], d["max"]) for d in weakest))
        for f in (r.get("fixes") or [])[:5]:
            lines.append("Fix: %s" % f)
        if len(r.get("fixes") or []) > 5:
            lines.append("and %d more fixes in the file." % (len(r["fixes"]) - 5))
        lines.append("PageSpeed: %s." % r.get("pagespeed"))
    else:
        lines = ["Landing page brief for %s%s." % (r["topic"], (" (%s)" % r["market"]) if r.get("market") else "")]
        if r.get("avatar"):
            lines.append("This is the page for one seller avatar (%s): its ads link here with ?a=%s, and the page opens "
                         "with what those ads say first (\"%s\")." % (r.get("avatar_name") or r["avatar"], r["avatar"],
                                                                     r.get("callout", "")))
        lines.append("Headline drafts: %s." % "; ".join(r.get("headlines") or []))
        lines.append("Under it: %s" % r.get("subhead"))
        lines.append("%d placeholders to replace with true facts before it ships; the consent words go to counsel."
                     % (r.get("placeholders") or 0))
        if r.get("blocks"):
            lines.append("Copy blocks to fix first: %s." % "; ".join(r["blocks"]))
    if r.get("no_profile"):
        lines.append("Note: no business profile is set up, so the market, the name and the phone are placeholders.")
    if shown:
        lines.append("Files: %s" % shown)
    return "\n".join(lines)
