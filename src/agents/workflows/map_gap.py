"""map_gap: who is above us on Google Maps for the money searches, and what do all three have that we don't
(Scout's workflow, team/roster.yaml).

Out come the three businesses ahead of us (or the three a person names), compared with us on about thirty
checks, an action plan that copies only what all three do (each action with its numbers, a done-when and the
number to watch), a four-tab dashboard, two CSVs and the whole run as JSON, and what moved since the last run.
src/inbound/mapgap.py does the work; agents/autopilot/inbound_mapgap.py picks the sources and the money.

Inputs: keyword (one search instead of the money searches), rivals (up to three names or websites, comma
separated), refresh (yes to search again inside the 12 hours a run is kept for).

Money: it pays only on a live box, or when INBOUND_SPEND_WHEN_DRY=1 (the dry-box rule); otherwise it answers
from saved answers and free sources and says what a full run would search and cost. It writes nothing to any
account.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from .. import config, store
from ..autopilot import inbound_mapgap as stage
from ..autopilot import inbound_seo as seo
from inbound import mapgap, spendcap  # noqa: E402  (src/ is on the path; inbound_seo makes sure)

NAME = "map_gap"
NOW = None          # the selftest pins the clock
MAX_LINES = 12


def may_spend(task: dict) -> bool:
    return config.task_live(task) or (os.environ.get("INBOUND_SPEND_WHEN_DRY") or "").strip().lower() in (
        "1", "true", "yes", "on")


def _yes(v) -> bool:
    return str(v or "").strip().lower() in ("yes", "y", "true", "1", "on")


def run(task: dict) -> dict:
    folder = seo.run_folder(NAME, task)
    files = folder / "files"
    base = {"run_dir": str(folder)}
    p = seo.load_profile()
    gap = seo.profile_gap(p, ("business lat/lng or service_area.center",))
    if gap:
        return dict(base, ok=False, problem=gap)
    if mapgap.spot(p) is None:
        return dict(base, ok=False, problem="the profile has no business lat and lng (or service_area.center) to search "
                                            "the map from")
    inputs = store.payload_of(task).get("inputs") or {}
    keyword = str(inputs.get("keyword") or "").strip()
    named = mapgap.parse_rivals(inputs.get("rivals") or "")
    refresh = _yes(inputs.get("refresh"))
    st = stage.settings(seo.stage_block(stage.STAGE_ID))
    keywords = [keyword] if keyword else stage.keywords_for(p, st)
    allow = may_spend(task)
    now = NOW or datetime.now(timezone.utc)
    prev = mapgap.latest(keywords[0])
    if not refresh and mapgap.reusable(prev, keywords, named, now, allowed=allow):
        written = mapgap.write_files(prev, files, stage.last_grid(prev.get("main_keyword") or keywords[0]))
        return _result(base, task, prev, written, reused=True)
    serp, _cb = stage.serp_for(NAME, int(st["max_searches"]), allow)
    dfs = stage.dfs_for(NAME, float(st["max_usd"]), allow)
    try:
        run_ = stage.engine_run(p, st, keywords, serp=serp, dfs=dfs, model=stage.ai_model(allow), named=named,
                                fresh=refresh, now=now, allowed=allow)
    except ValueError as exc:
        return dict(base, ok=False, problem=str(exc))
    cost = run_["cost"]
    if cost.get("model_usd"):
        spendcap.book(float(cost["model_usd"]))
    seo.book_task(task, float(cost.get("total_usd") or 0.0), "map gap, %d searches, $%.2f of DataForSEO" % (
        cost["serpapi_searches"], cost["dataforseo_usd"]))
    would = "" if allow else _would(p, st, keywords)
    if not any(m.get("rows") for m in run_["map"]):
        why = next(iter((run_.get("search_errors") or {}).values()), "") or "no places came back"
        if not allow:
            return dict(base, ok=False, problem="this box does not spend (dry), and no map answer was saved for these "
                                                "searches. %s" % would)
        return dict(base, ok=False, problem="the map could not be read (%s)" % str(why)[:160])
    mapgap.save(run_)
    written = mapgap.write_files(run_, files, stage.last_grid(run_["main_keyword"]))
    return _result(base, task, run_, written, would=would)


def _would(p: dict, st: dict, keywords: list[str]) -> str:
    pl = stage.plan_for(p, st, keywords)
    return ("A full run would make %s (INBOUND_SPEND_WHEN_DRY=1 or a live box lets it pay)." % mapgap.plan_head(pl))


def _result(base: dict, task: dict, run_: dict, written: list[str], *, reused: bool = False, would: str = "") -> dict:
    tid = task.get("id")
    folder = seo.run_folder(NAME, task) / "files"
    lines: list[str] = []
    pos = "; ".join("'%s' %s" % (kw, mapgap.position_text(run_["positions"].get(kw)) if kw not in (run_.get("search_errors") or {})
                                 else "not searched") for kw in run_["keywords"])
    lines.append("Your place on the map: %s." % pos)
    for i, a in enumerate(mapgap.top_actions(run_), 1):
        lines.append("%d. %s Done when: %s." % (i, a["text"], a["done_when"]))
    moved = [m for m in run_.get("moved") or []][:3]
    if moved:
        lines.append("Since the last run: %s" % " ".join(moved))
    gone = list(run_.get("notes") or []) + list(run_.get("unmeasured") or [])
    if gone:
        lines.append("Not measured: %s." % "; ".join(x.rstrip(".") for x in gone[:3]))
    if would:
        lines.append(would)
    links = []
    for name, label in (("map_gap.html", "Dashboard"), ("checks.csv", "checks"), ("actions.csv", "actions")):
        if name in written:
            links.append("%s: %s" % (label, seo.link(tid, folder / name)))
    if links:
        lines.append("; ".join(links))
    cost = run_.get("cost") or {}
    tail = ("Saved from %s, nothing searched again (refresh: yes searches again)." % mapgap.short_day(run_.get("date") or "")
            if reused else mapgap.cost_line(cost))
    lines.append(("%s %s" % (tail, mapgap.next_line(run_))).strip())
    head = run_.get("verdict") or "The map gap"
    keep = lines[:MAX_LINES - 1]
    if len(lines) > len(keep):
        keep[-1] = lines[-1]
    return dict(base, ok=True, head=head, lines=keep, files=written, reused=reused, rivals=mapgap.latest_rivals_of(run_),
                counts=run_.get("counts"), cost=cost)


def render(task: dict, result: dict) -> str:
    """At most twelve Slack lines: the verdict, our place, the top three actions, what moved, what could not be
    measured, the files and what the run cost."""
    if not result.get("ok"):
        return "The map gap did not run: %s" % (result.get("problem") or "no reason given")
    out = [result.get("head") or "The map gap"] + [str(x) for x in (result.get("lines") or [])]
    return "\n".join(out[:MAX_LINES])
