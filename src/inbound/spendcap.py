"""The inbound team's own day caps, apart from the brain's shared AGENTS_DAILY_CAP_USD (which the Slack
turns use): a busy rank grid or citation audit must never leave the team unable to answer.

  INBOUND_SERPAPI_DAILY   SerpApi searches a day across every inbound workflow and stage (default 400;
                          the plan's 15,000 a month is shared with research)
  INBOUND_DAILY_USD       dollars a day of inbound vendor and model spend (default 10)
  INBOUND_DATAFORSEO_DAILY_USD  dollars a day of DataForSEO calls, inside the line above (default 5)

searcher(label) returns the on_search callback a serp.SerpApi takes: it counts each search before it is
made and raises SearchBudget once a cap is reached, so nothing past the cap is ever paid for. Counters
live in the inbound history store by business day (UTC date is close enough for a cap).
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from . import history
from .serp import SearchBudget


def _day() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return default


def searches_today() -> int:
    return int(float(history.kv_get("cap:searches:%s" % _day(), "0") or 0))


def usd_today() -> float:
    return float(history.kv_get("cap:usd:%s" % _day(), "0") or 0)


def searches_left() -> int:
    return max(0, int(_num("INBOUND_SERPAPI_DAILY", 400)) - searches_today())


def usd_left() -> float:
    return max(0.0, _num("INBOUND_DAILY_USD", 10.0) - usd_today())


def book(usd: float, searches: int = 0) -> None:
    d = _day()
    if searches:
        history.kv_set("cap:searches:%s" % d, str(searches_today() + searches))
    if usd:
        history.kv_set("cap:usd:%s" % d, "%.5f" % (usd_today() + usd))


def searcher(label: str = "", max_searches: int | None = None):
    """The on_search callback for serp.SerpApi: refuses past the day caps, or past max_searches for
    this one run, and books each search that goes ahead."""
    run = {"n": 0}

    def on_search(engine: str, usd: float) -> None:
        if max_searches is not None and run["n"] >= max_searches:
            raise SearchBudget("%s: this run's limit of %d searches is reached" % (label or "inbound", max_searches))
        if searches_left() <= 0:
            raise SearchBudget("the inbound team's %d searches for today are used" % int(_num("INBOUND_SERPAPI_DAILY", 400)))
        if usd_left() < usd:
            raise SearchBudget("the inbound team's $%.2f for today is spent" % _num("INBOUND_DAILY_USD", 10.0))
        run["n"] += 1
        book(usd, 1)

    on_search.count = run          # type: ignore[attr-defined]  (callers read on_search.count["n"])
    return on_search


def may_spend(usd: float) -> bool:
    return usd_left() >= usd


def dataforseo_today() -> float:
    return float(history.kv_get("cap:dfs:%s" % _day(), "0") or 0)


def dataforseo_hooks(label: str = ""):
    """(on_call, on_cost) for an inbound.dataforseo.Client. on_call refuses a call before it is made once
    INBOUND_DATAFORSEO_DAILY_USD (default 5) or the team's INBOUND_DAILY_USD would be passed; on_cost books
    what each call really cost (the response's own `cost`) to both."""
    from .dataforseo import Budget

    def on_call(path: str, est: float) -> None:
        cap = _num("INBOUND_DATAFORSEO_DAILY_USD", 5.0)
        if dataforseo_today() + est > cap + 1e-9:
            raise Budget("%s: the inbound team's $%.2f of DataForSEO for today is spent" % (label or "inbound", cap))
        if usd_left() < est:
            raise Budget("%s: the inbound team's $%.2f for today is spent" % (label or "inbound",
                                                                            _num("INBOUND_DAILY_USD", 10.0)))

    def on_cost(path: str, usd: float) -> None:
        history.kv_set("cap:dfs:%s" % _day(), "%.5f" % (dataforseo_today() + usd))
        book(usd)

    return on_call, on_cost
