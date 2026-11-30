"""visual_distress_refresh (kind visualdistress): keep the records the team works scored by DataSift's Visual Distress model.

Driving for dollars without the driving, on a schedule. The stage reads its scope (saved presets,
lists, tags), leaves out everything DataSift analysed in the last `fresh_days` (scored or not: a
house with no Street View is charged too, and is never paid for twice) and anything that is not a
single-family house unless `single_family: false`, quotes what is left (free), checks the quote
against the stage, autopilot and brain day caps, and only then starts the run. The engine is
src/visual_distress_api.py, the same code the command line and the community skill run.

A run is not waited on: DataSift queues it as an activity, and the next run of the stage reads how
the jobs it started came out (scored, no Street View, not a house). The score lands on the record,
where presets filter it directly (visual_distress_score [70, 100]), so nothing here tags a band.

Block keys:
  presets, lists, tags   the scope, by title (presets each count on their own; lists and tags are any of)
  single_family          default true; false also sends records with another or no structure type
  fresh_days             default 365: a record analysed in this many days is not sent again
  per_run                default 1000: the most records one run sends
  min_batch              default 20: fewer waiting than this waits for the next run (no per-record route)
  add_tags               tags DataSift attaches to each record it scores
  daily_usd              the stage's own day cap, beside the autopilot and brain caps
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from .. import store
from . import ledger
from .stages import Ctx, _list

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import visual_distress_api as vd  # noqa: E402

LIST_KEYS = ("presets", "lists", "tags", "add_tags")
INT_KEYS = {"fresh_days": 0, "per_run": 1, "min_batch": 1}
OPEN_KEY = "autopilot:visual_distress:%s:open"


def client_on(crm) -> vd.Client:
    """The engine's client riding the brain's budgeted DataSift client: every request counts against
    the app's shared budget and its 429 handling, and an HTTP error reaches the engine as its own
    ApiError, so a 404 (no full result) or a 409 (duplicate run) reads the same as on the command line."""
    def transport(method, path, body, headers):
        try:
            return crm.call(path, method, body, headers=headers or None)
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "code", None)
            if isinstance(code, int):
                raise vd.ApiError(code, method, path, getattr(exc, "body", "") or str(exc)) from None
            raise
    return vd.Client(key="brain", transport=transport, min_gap=0, sleep=time.sleep)


def block_problems(st) -> list[str]:
    out = []
    for k in LIST_KEYS:
        v = st.get(k)
        if v is not None and (not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v)):
            out.append("stage %s: %s lists titles, as the account spells them" % (st.id, k))
    if not any(st.get(k) for k in ("presets", "lists", "tags")):
        out.append("stage %s: name what to score (presets, lists or tags)" % st.id)
    for k, floor in INT_KEYS.items():
        v = st.get(k)
        if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v < floor):
            out.append("stage %s: %s must be a whole number of %d or more" % (st.id, k, floor))
    pr = st.get("per_run")
    if isinstance(pr, int) and pr > 5000:
        out.append("stage %s: per_run over 5000 is several hours of DataSift jobs; split the scope" % st.id)
    sf = st.get("single_family")
    if sf is not None and not isinstance(sf, bool):
        out.append("stage %s: single_family is true or false" % st.id)
    return out


def _selections(st) -> list[vd.Selection]:
    common = dict(single_family=st.get("single_family") is not False,
                  fresh_days=int(st.get("fresh_days") if st.get("fresh_days") is not None else vd.FRESH_DAYS))
    sels = [vd.Selection(preset=p, **common) for p in _list(st.get("presets"))]
    if st.get("lists") or st.get("tags"):
        sels.append(vd.Selection(lists=_list(st.get("lists")), tags=_list(st.get("tags")), **common))
    return sels


def _read_open(ctx: Ctx, api: vd.Client) -> None:
    """How the jobs the last live run started came out, said once each, then forgotten."""
    raw = store.kv_get(OPEN_KEY % ctx.stage.id)
    jobs = json.loads(raw) if raw else []
    if not jobs:
        return
    still, claimed = [], set()
    for j in jobs:
        started = vd._parse_time(j.get("started")) or ctx.now
        a = vd.find_activity(api, started, int(j.get("size") or 0), claimed)
        if not a or a.get("status") not in ("complete", "completed", "failed", "error", "cancelled"):
            still.append(j)
            continue
        claimed.add(a.get("uuid"))
        m = a.get("meta") or {}
        ctx.out.tally["scored (earlier run)"] += int(m.get("properties_scored") or 0)
        ctx.out.tally["no Street View (earlier run)"] += int(m.get("no_results") or 0)
        ctx.out.tally["not a house (earlier run)"] += int(m.get("wrong_property_type") or 0)
    store.kv_set(OPEN_KEY % ctx.stage.id, json.dumps(still))
    if still:
        ctx.out.line("%d job%s from an earlier run still running at DataSift" % (len(still), "" if len(still) == 1 else "s"))


def run_visualdistress(ctx: Ctx) -> None:
    st = ctx.stage
    api = client_on(ctx.crm)
    try:
        _read_open(ctx, api)
    except Exception as exc:  # noqa: BLE001  (an unreadable feed must not stop new scoring)
        ctx.out.problem("the activity feed could not be read (%s)" % str(exc)[:160])
    send, scores, records, recent = [], {}, 0, 0
    for sel in _selections(st):
        try:
            p = vd.plan(api, sel)
        except vd.Refused as exc:
            ctx.out.problem("%s: %s" % (sel.label(), exc))
            continue
        records += p["records"]
        recent += p["analysed_recently"]
        scores.update(p["scores"])
        send += [u for u in p["send"] if u not in send]
    bands = {name: sum(1 for s in scores.values() if vd.band(s) == name) for _, _, name in vd.BANDS}
    ctx.out.found = len(send)
    ctx.out.tally["records in scope"] = records
    ctx.out.tally["already scored"] = len(scores)
    for name, n in bands.items():
        if n:
            ctx.out.tally["scored %s" % name.lower()] = n
    per_run = int(st.get("per_run") or vd.BATCH)
    floor = int(st.get("min_batch") or vd.MIN_BATCH)
    todo = send[:per_run]
    if not todo:
        ctx.out.head = "Visual Distress: every record in scope was analysed in the last %d days (%d scored)." % (
            int(st.get("fresh_days") if st.get("fresh_days") is not None else vd.FRESH_DAYS), len(scores))
        return
    if len(todo) < floor:
        ctx.out.head = "Visual Distress: %d record%s to score, under the batch floor of %d; they wait for the next run." % (
            len(todo), "" if len(todo) == 1 else "s", floor)
        return
    try:
        priced = vd.quote_plan(api, {"send": todo})
    except vd.Refused as exc:
        ctx.out.problem("the quote was refused: %s" % exc)
        ctx.out.head = "Visual Distress: nothing scored, the quote was refused."
        return
    cost = float(priced["cost"] or 0)
    ok, why = ctx.budget(cost)
    if not ok:
        ctx.out.problem("%d records would cost $%.2f, over the %s" % (priced["records"], cost, why))
        ctx.out.head = "Visual Distress: %d records waiting; today's cap is used." % len(send)
        return
    ctx.reserve(cost)
    left = len(send) - len(todo)
    tail = " (%d more wait for later runs)" % left if left else ""
    if not ctx.live:
        ctx.out.tally["records to score"] = priced["records"]
        ctx.settle(cost, 0, "visual distress")
        ctx.out.head = "Visual Distress: would score %d records in %d job%s for $%.2f%s." % (
            priced["records"], len(priced["jobs"]), "" if len(priced["jobs"]) == 1 else "s", cost, tail)
        return
    started, paid, opened = 0, 0.0, []
    tags = _list(st.get("add_tags")) or None
    for job in priced["jobs"]:
        when = datetime.now(timezone.utc)
        try:
            res = ctx.write("visual distress run", api.start, job["uuids"], tags) or {}
        except vd.ApiError as exc:
            ctx.out.problem("DataSift refused a job of %d records (%s %s); nothing in it was charged" % (
                len(job["uuids"]), exc.code, exc.json().get("code") or exc.body[:80]))
            break
        job_cost = float(res.get("cost") or 0)
        paid += job_cost
        started += len(job["uuids"])
        opened.append({"started": when.isoformat(), "size": len(job["uuids"])})
        ledger.event(ctx.run_id, st.id, "", "visual_distress",
                     {"records": len(job["uuids"]), "quote": job["quote"], "response": res}, usd=job_cost)
    if opened:
        raw = store.kv_get(OPEN_KEY % st.id)
        store.kv_set(OPEN_KEY % st.id, json.dumps((json.loads(raw) if raw else []) + opened))
    ctx.settle(cost, paid, "visual distress")
    ctx.out.acted = started
    ctx.out.head = "Visual Distress: started %d records in %d job%s for $%.2f%s; results land within minutes." % (
        started, len(opened), "" if len(opened) == 1 else "s", paid, tail)
