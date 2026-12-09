"""keyword_map: the keyword map (Scout's workflow, team/roster.yaml).

inbound/fanout.py builds it: every seller search worth having in the service area, its local volume (or "no
data"), intent, the page type it needs, its cluster (a seller situation), one main keyword per page, the page that
already targets it (or "missing"), and a priority. A missing page is recommended only when four tests hold: demand,
results that show pages dedicated to the topic, the business offers it, and the page would be at least 50%
different from its siblings. It files keyword_map.csv and keyword_map.md and saves the map in the inbound history,
where the SEO plan, the content calendar, the map gap and the rank grid read it.

Inputs: `refresh` (yes builds it again when today's map exists) and `max_serp_checks` (the organic searches for the
results test, default 10, at most 25).

Money: DataForSEO when DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD are set (two search volume tasks, a Labs ideas
call and a related-keywords call, difficulty, about 18 organic searches and 8 autocomplete reads: about $0.30 at
list prices, capped by KEYWORD_MAP_MAX_USD, default 1.00, and the team's INBOUND_DATAFORSEO_DAILY_USD); else SerpApi
searches at $0.01 inside the inbound day caps, with volume from Keyword Planner or Search Console for free. It pays
only on a live box, or a free one where a live stage queued it, or with INBOUND_SPEND_WHEN_DRY=1; otherwise it
builds from what is free (the seeds, Search Console, Keyword Planner, cached search answers) and says what a paid
run would search and cost.
"""
from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path

from .. import config, slack, store

NAME = "keyword_map"
CLIENT = None       # tests: a DataForSEO-shaped client, or callable(allow) -> client; None builds the real one
SERP = None         # tests: a SerpApi-shaped client; None builds one with the inbound team's caps
CRAWL = None        # tests: (profile) -> crawled pages; None reads the site with siteaudit.crawl
ADS = None          # tests: a Google Ads client for Keyword Planner; None uses inbound.gads.client
MAX_CHECKS = 25


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _setting(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return default


def may_spend(task: dict) -> bool:
    return config.task_live(task) or (os.environ.get("INBOUND_SPEND_WHEN_DRY") or "").strip().lower() in (
        "1", "true", "yes", "on")


def _yes(v) -> bool:
    return str(v or "").strip().lower() in ("1", "yes", "true", "y", "on", "refresh")


def _checks(payload: dict) -> int:
    inputs = payload.get("inputs") or {}
    raw = str(inputs.get("max_serp_checks") or "")
    m = re.match(r"\s*(\d{1,3})\s*$", raw) or re.search(r"\bmax_serp_checks\s*[:=]?\s*(\d{1,3})\b",
                                                         str(payload.get("details") or ""), re.I)
    return max(0, min(int(m.group(1)), MAX_CHECKS)) if m else 10


def _client(allow: bool):
    from inbound import dataforseo, spendcap
    if CLIENT is not None:
        return CLIENT(allow) if callable(CLIENT) else (CLIENT if allow else None)
    if not allow or not dataforseo.ready():
        return None
    hooks = dict(zip(("on_call", "on_cost"), spendcap.dataforseo_hooks(NAME)))
    return dataforseo.client(max_usd=_setting("KEYWORD_MAP_MAX_USD", 1.0), **hooks)


def _serp(allow: bool, cap: int):
    from inbound import history, spendcap
    from inbound import serp as serp_mod
    if SERP is not None:
        return SERP
    if allow:
        on_search = spendcap.searcher(NAME, cap)
    else:
        def on_search(engine: str, usd: float) -> None:
            raise serp_mod.SearchBudget("this box does not spend on searches (dry); only cached answers were read")
    return serp_mod.SerpApi(cache_dir=history.files_dir("serp_cache"), cache_hours=72, on_search=on_search)


CRAWL_FRESH_DAYS = 7    # a crawl the SEO stages kept this recently is read instead of crawling again


def _pages(p: dict, today=None) -> tuple[list[dict], str]:
    if CRAWL is not None:
        try:
            return list(CRAWL(p) or []), ""
        except Exception as exc:  # noqa: BLE001
            return [], "the site could not be read (%s)" % str(exc)[:120]
    site = str(((p.get("business") or {}).get("site")) or "").strip()
    if not site:
        return [], "business.site is not set, so no site pages were read"
    from ..autopilot import inbound_seo as seo
    try:
        last = seo.last_crawl(site) or {}
        day = str(last.get("day") or "")
        if last.get("pages") and today is not None and day and \
                (today - date.fromisoformat(day[:10])).days <= CRAWL_FRESH_DAYS:
            return list(last["pages"]), "read the site's crawl from %s (%d pages)" % (day[:10], len(last["pages"]))
    except Exception:  # noqa: BLE001  (no kept crawl: crawl now)
        pass
    try:
        from inbound import siteaudit
        limit = int(((p.get("links") or {}).get("max_pages")) or 60)
        delay = float(seo.CRAWL_DELAY) if seo.CRAWL_DELAY is not None else 0.6
        got = siteaudit.crawl(site, max_pages=max(1, min(limit, 200)), delay_s=delay, session=seo.http(), profile=p)
    except Exception as exc:  # noqa: BLE001
        return [], "the site could not be read (%s)" % str(exc)[:120]
    pages = got.get("pages") or []
    if pages and today is not None:
        seo.save_crawl(got, site, today.isoformat())
    return pages, "read %d page%s of the site" % (len(pages), "" if len(pages) == 1 else "s")


def run(task: dict) -> dict:
    from inbound import dataforseo, fanout
    from inbound import profile as prof
    from ..autopilot import inbound_content as ic
    from ..autopilot import inbound_seo as seo
    folder = _folder(task)
    payload = store.payload_of(task)
    p = ic.profile_now()
    why = ic.profile_problem(p)
    if why:
        return {"ok": False, "problem": why, "run_dir": str(folder)}
    inputs = payload.get("inputs") or {}
    refresh = _yes(inputs.get("refresh")) or bool(re.search(r"\brefresh\b", str(payload.get("details") or ""), re.I))
    checks = _checks(payload)
    today = ic.business_today()
    old = fanout.load()
    reused = bool(old.get("rows")) and old.get("day") == today.isoformat() and not refresh
    allow = may_spend(task)
    notes: list[str] = []
    if reused:
        result = old
    else:
        rows, note, failed = ic.search_rows(p, 28)
        if note and not rows:
            notes.append(note)
        pages, crawl_note = _pages(p, today)
        if crawl_note:
            notes.append(crawl_note)
        client = _client(allow)
        serp = _serp(allow, fanout.HEAD_SEARCHES + fanout.MAX_AUTOCOMPLETE + checks)
        result = fanout.build(p, client=client, serp=serp, gsc_rows=rows or [], pages=pages, max_serp_checks=checks,
                              ads=ADS, earlier=ic.earlier_drafts(), today=today, cache_only=not allow)
        fanout.save(result)
        cost = result.get("cost") or {}
        usd = float(cost.get("dataforseo_usd") or 0) + float(cost.get("serpapi_usd") or 0)
        seo.book_task(task, usd, "keyword map: DataForSEO $%.4f, %d SerpApi searches" % (
            float(cost.get("dataforseo_usd") or 0), int(cost.get("serpapi_searches") or 0)))
    files = folder / "files"
    (files / "keyword_map.csv").write_bytes(fanout.rows_csv(result.get("rows") or []).encode("utf-8"))
    business = (p.get("business") or {}).get("name") or ""
    (files / "keyword_map.md").write_bytes(fanout.markdown(result, business).encode("utf-8"))
    would = ""
    if not allow and not reused:
        est = fanout.estimate(checks, dataforseo_on=dataforseo.ready())
        would = ("this box does not spend (dry), so the map used only free sources; a paid run would cost %s" %
                 est["text"])
    return {"ok": True, "run_dir": str(folder), "files": ["keyword_map.csv", "keyword_map.md"],
            "lines": fanout.answer_lines(result, 8), "counts": result.get("counts") or {},
            "cost": result.get("cost") or {}, "reused": reused, "would": would, "notes": notes,
            "example": prof.is_example(p), "checks": checks}


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        return "No keyword map yet: %s." % str(result.get("problem") or "no reason given").rstrip(".")
    lines = ["Keyword map%s:" % (" (already built today; say refresh to build it again)" if result.get("reused") else "")]
    if result.get("example"):
        lines.append("This uses the invented example business; set up the real profile before building pages.")
    lines += list(result.get("lines") or [])
    if result.get("would"):
        lines.append("%s." % (result["would"][:1].upper() + result["would"][1:]).rstrip("."))
    shown = [("%s: %s" % (n, u)) if u else n for n, u in
             [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]]
    if shown:
        lines.append("Files: " + "; ".join(shown))
    return "\n".join(lines[:12])
