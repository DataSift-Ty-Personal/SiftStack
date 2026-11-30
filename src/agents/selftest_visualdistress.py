"""Visual Distress selftest: the visual_distress_refresh stage and Atlas's visual_distress workflow
against a fake DataSift (the records search, titles, the scoring action's quote and run, the
activity feed and the full results route). Zero network. Every id, street and title is invented.
"""
from __future__ import annotations

import copy
import json
from datetime import date, datetime, timezone
from pathlib import Path

from . import config
from .selftest_autopilot import EMPLOYEES, ET

NOW = datetime(2026, 11, 29, 2, 5, tzinfo=ET).astimezone(timezone.utc)
PLAYBOOK = {
    "business": {"tz": "America/New_York", "hours": "09:00-18:00", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
    "caps": {"daily_usd": 25, "record_usd": 1.0},
    "people": {"callers": ["Emerson"]},
    "stages": {"visual_distress_refresh": {"kind": "visualdistress", "owner": "analysis", "mode": "live",
                                           "schedule": "Sun 02:05", "tags": ["Demo Tag"], "per_run": 1000,
                                           "min_batch": 20, "daily_usd": 5}},
}


def _u(n: int) -> str:
    return "00000000-0000-4000-9000-%012d" % n


class FakeDS:
    """The brain's DataSift client shape (call(path, method, body, headers=)) over invented records."""

    def __init__(self, n=40, price=0.0):
        import visual_distress_api as vd
        self.vd = vd
        self.records = [{"uuid": _u(i), "dataflik_id": str(700000 + i), "score": None, "analysed": None,
                         "tags": ["G-1"] if i <= 30 else ["G-2"], "lists": ["L-1"],
                         "structure": "Single Family Residential" if i % 15 else "Duplex",
                         "address": {"street": "%d Sample Ave" % i, "city": "Demotown", "state": "ZZ", "zip5": "00001"}}
                        for i in range(1, n + 1)]
        self.price = price
        self.runs, self.quotes, self.activities, self.results = [], [], [], {}

    def _match(self, r, must):
        for k, v in must.items():
            if k == "properties" and r["uuid"] not in v:
                return False
            if k == "any_tags" and not set(r["tags"]) & set(v):
                return False
            if k == "any_lists" and not set(r["lists"]) & set(v):
                return False
            if k == "any_structure_type" and r["structure"] not in v:
                return False
            if k == "visual_distress_score" and (r["score"] is None or not v[0] <= r["score"] <= v[1]):
                return False
            if k == "last_visual_distress_date" and (r["analysed"] is None or not v[0] <= r["analysed"] <= v[1]):
                return False
            if k == "search" and not r["address"]["street"].lower().startswith(v.split(":", 1)[1].lower()):
                return False
        return True

    def call(self, path, method="GET", body=None, headers=None):
        vd = self.vd
        base = path.split("?")[0]
        if base == "/api/internal/property/" and (headers or {}).get("x-http-method-override") == "GET":
            rows = [r for r in self.records if self._match(r, body["query"]["must"])]
            if body.get("ordering") == "-visual_distress_score":
                rows.sort(key=lambda r: -(r["score"] or -1))
            off, lim = body.get("offset", 0), body.get("limit", 250)
            return {"count": len(rows), "results": [{"uuid": r["uuid"], "dataflik_id": r["dataflik_id"],
                                                     "visual_distress_score": r["score"], "address": r["address"],
                                                     "investor_score": 40, "has_phones": True} for r in rows[off:off + lim]]}
        if base == "/api/internal/tag/":
            return {"results": [{"uuid": "G-1", "title": "Demo Tag"}, {"uuid": "G-2", "title": "Other Tag"}]}
        if base == "/api/internal/list/":
            return {"results": [{"uuid": "L-1", "title": "Demo List"}]}
        if base == vd.RUN_PATH:
            ids = body["query"]["must"]["properties"]
            n = sum(1 for r in self.records if r["uuid"] in ids)
            if body.get("estimate"):
                self.quotes.append(body)
                return {"cost": round(self.price * n, 2), "number_of_records": n, "cost_per_record": self.price,
                        "balance": 50.0, "estimated_seconds": 420}
            if body.get("expected_count") != n:
                raise vd.ApiError(409, method, path, json.dumps({"code": "expected_count_mismatch"}))
            self.runs.append(body)
            self.activities.insert(0, {"uuid": "ACT-%d" % len(self.runs), "type": "visual_distress", "status": "complete",
                                       "total": n, "processed": n,
                                       "created": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                                       "meta": {"total_properties": n, "properties_scored": n - 1, "no_results": 1,
                                                "wrong_property_type": 0, "final_cost": round(self.price * n, 2)}})
            for i, r in enumerate(r for r in self.records if r["uuid"] in ids):
                r["analysed"] = date.today().isoformat()
                r["score"] = None if i == 0 else 30 + (i * 7) % 70
            return {"cost": round(self.price * n, 2), "number_of_records": n, "cost_per_record": self.price,
                    "balance": 50.0, "estimated_seconds": 420}
        if base == "/api/internal/activity/":
            return {"results": self.activities}
        if base.endswith("/visual-distress-results/"):
            u = base.split("/")[4]
            r = next((x for x in self.records if x["uuid"] == u), None)
            if r and r["score"] is not None and r["score"] >= 80:
                return {"score": r["score"], "score_version": "20260921", "pano_id": "pano-%s" % u[-4:],
                        "photo_date": "2024-05-01", "result": {"photo_quality_score": 97, "house_visible_score": 95,
                                                               "status": "scored", "bad_roof_score": 85,
                                                               "abandoned_score": 74, "distress_explanation": "Worn roof."}}
            raise vd.ApiError(404, method, path, '{"detail": "No Visual Distress result for this record."}')
        if base.startswith("/api/internal/property/"):
            u = base.split("/")[4]
            r = next(x for x in self.records if x["uuid"] == u)
            return {"uuid": u, "visual_distress_score": r["score"], "address": r["address"]}
        raise AssertionError("unexpected call %s %s" % (method, path))


def run(check, tmp: Path) -> None:
    import visual_distress_api as vd
    from . import store
    from .workflows import visual_distress as wf
    saved = (config.DATA_DIR, config.RUNS_DIR, config.MODE, wf.API, vd.OUT, config.DB_PATH)
    config.DATA_DIR = Path(tmp) / "visualdistress"
    config.RUNS_DIR = config.DATA_DIR / "runs"
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    # Its own database, always: run on its own (outside selftest.main) a section would otherwise write
    # ledger rows into the real output/agents/agents.db.
    config.DB_PATH = config.DATA_DIR / "selftest_visualdistress.db"
    vd.OUT = config.DATA_DIR / "engine"
    store.init()
    try:
        _stage(check, store, vd)
        _workflow(check, store, vd, wf)
    finally:
        config.DATA_DIR, config.RUNS_DIR, config.MODE, wf.API, vd.OUT, config.DB_PATH = saved


def _stage(check, store, vd) -> None:
    from .autopilot import ledger, policy, registry, sweep, visualdistress
    print("  the weekly scoring stage")
    pol = policy.parse(copy.deepcopy(PLAYBOOK), EMPLOYEES)
    check(registry.EXTRA.get("visualdistress") == ("visualdistress", "run_visualdistress", "paid", False, False)
          and pol.stage("visual_distress_refresh").spend == "paid",
          "the stage is registered as paid: DataSift charges each record a run takes")
    bad = copy.deepcopy(PLAYBOOK)
    bad["stages"]["visual_distress_refresh"].pop("tags")
    try:
        policy.parse(bad, EMPLOYEES)
        check(False, "a stage with nothing to score is refused when the playbook loads")
    except Exception as exc:  # noqa: BLE001
        check("name what to score" in str(exc), "a stage with nothing to score is refused when the playbook loads")

    fake = FakeDS()
    config.MODE = "live"
    s = sweep.run("visual_distress_refresh", crm=fake, now=NOW, pol=pol, plan=True)
    check(fake.runs == [] and s.writes == 0, "a plan run starts nothing")
    check(fake.quotes and all(q.get("estimate") is True and q.get("dry_run") is True for q in fake.quotes),
          "a plan run still quotes, with estimate and dry_run both set")
    check("would score 28 records" in s.head, "the plan names how many single-family records it would score: %s" % s.head)

    s = sweep.run("visual_distress_refresh", crm=fake, now=NOW, pol=pol)
    run = fake.runs[0]
    check(len(fake.runs) == 1 and run["expected_count"] == 28 and "select_all" not in run,
          "the live run sends exactly the quoted records with expected_count, never the whole account")
    check(not any(r["structure"] == "Duplex" for r in fake.records if r["uuid"] in run["query"]["must"]["properties"]),
          "records that are not single family are never sent (each would be charged)")
    events = ledger.events(action="visual_distress")
    check(len(events) == 1 and s.acted == 28, "the run is in the ledger: %d events, %d acted" % (len(events), s.acted))

    s2 = sweep.run("visual_distress_refresh", crm=fake, now=NOW, pol=pol)
    check(len(fake.runs) == 1, "the next run sends nothing already analysed, scored or not")
    check(s2.tally.get("scored (earlier run)") == 27 and s2.tally.get("no Street View (earlier run)") == 1,
          "the next run says how the earlier job came out: %s" % dict(s2.tally))
    check("analysed in the last 365 days" in s2.head, "and says the scope is done: %s" % s2.head)

    few = FakeDS(n=12)
    s3 = sweep.run("visual_distress_refresh", crm=few, now=NOW, pol=pol)
    check(few.runs == [] and few.quotes == [] and "batch floor of 20" in s3.head,
          "fewer than the batch floor wait for the next run, unquoted: %s" % s3.head)

    dear = FakeDS(price=0.5)
    s4 = sweep.run("visual_distress_refresh", crm=dear, now=NOW, pol=pol)
    check(dear.runs == [] and any("stage cap" in p for p in s4.problems),
          "a quote over the stage's day cap starts nothing and says why: %s" % s4.problems)
    store.kv_set(visualdistress.OPEN_KEY % "visual_distress_refresh", "[]")
    config.MODE = "dry"


def _workflow(check, store, vd, wf) -> None:
    print("  Atlas's workflow")
    fake = FakeDS()
    from .autopilot.visualdistress import client_on
    wf.API = client_on(fake)
    n = [94000]

    def task(inputs):
        n[0] += 1
        return {"id": n[0], "payload": json.dumps({"inputs": inputs}), "source": "slack"}

    r = wf.run(task({}))
    check(r["mode"] == "refused" and "name a list or a tag" in wf.render({}, r), "an ask with nothing named is refused")

    config.MODE = "live"
    r = wf.run(task({"tag": "Demo Tag"}))
    check(r["mode"] == "quote" and fake.runs == [] and r["quote"]["to_score"] == 28,
          "with no approved count it quotes and runs nothing")
    text = wf.render({}, r)
    check("approve 28 records" in text and chr(0x2014) not in text, "the reply asks for the exact count: %s" % text[:160])

    config.MODE = "dry"
    r = wf.run(task({"tag": "Demo Tag", "approved_count": 28}))
    check(r["mode"] == "quote" and fake.runs == [] and "not live" in wf.render({}, r),
          "an approved count on a box that is not live still runs nothing, and says why")

    config.MODE = "live"
    r = wf.run(task({"tag": "Demo Tag", "approved_count": 27}))
    check(r["mode"] == "refused" and fake.runs == [], "a count that does not match the quote is refused")
    r = wf.run(task({"tag": "Demo Tag", "approved_count": 28, "top": 3}))
    check(r["mode"] == "started" and len(fake.runs) == 1 and fake.runs[0]["expected_count"] == 28,
          "the approved run queues exactly the quoted records")
    check("Started scoring 28 records in 1 DataSift job" in wf.render({}, r),
          "the reply says what started and to ask again, without holding the people lane on the jobs")

    r = wf.run(task({"tag": "Demo Tag", "top": 3}))
    check(r["mode"] == "read" and len(fake.runs) == 1, "asked again with nothing left to score, the reply is the read")
    check(any(f.endswith(".csv") for f in r["files"]), "the ranked list is attached: %s" % r["files"])
    text = wf.render({}, r)
    check("Bands:" in text and "records/properties/" in text and len(r["top"]) == 3,
          "the reply gives the bands and the top records with their links")

    top = max((x for x in fake.records if x["score"] is not None), key=lambda x: x["score"])
    r = wf.run(task({"address": top["address"]["street"]}))
    text = wf.render({}, r)
    check(r["mode"] == "record" and str(top["score"]) in text and "Record:" in text, "one house by its street: %s" % text[:120])
    config.MODE = "dry"
