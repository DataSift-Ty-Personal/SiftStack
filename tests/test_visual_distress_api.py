"""Visual Distress on the Open API key: the selection, the quote, the gates, the run and the reads,
against a fake DataSift. Zero network. Every record id, street and title here is invented."""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

import visual_distress_api as vd  # noqa: E402

TODAY = vd._today()


def _u(n: int) -> str:
    return "00000000-0000-4000-8000-%012d" % n


class FakeDS:
    """Just enough of DataSift: the records search (the filter keys this module sends), titles,
    presets, the visual distress action (estimate, dry run, run), the activity feed, records and
    the full results route."""

    def __init__(self, n=30, price=0.0, refuse_first_run=None):
        self.records = []
        for i in range(1, n + 1):
            self.records.append({
                "uuid": _u(i), "dataflik_id": str(900000 + i), "visual_distress_score": None, "analysed": None,
                "lists": ["L-1"] if i <= 20 else ["L-2"], "tags": ["T-1"] if i % 2 else ["T-2"],
                "structure": "Single Family Residential" if i % 10 else "Condominium",
                "created": "2026-0%d-15" % (1 + i % 9), "address": {"street": "%d Example St" % i, "city": "Testville",
                                                                      "state": "TN", "zip5": "37000"}})
        self.lists = [{"uuid": "L-1", "title": "Demo List"}, {"uuid": "L-2", "title": "Other List"}]
        self.tags = [{"uuid": "T-1", "title": "Demo"}, {"uuid": "T-2", "title": "demo"}]
        self.price = price
        self.refuse_first_run = refuse_first_run
        self.activities = []
        self.runs = []
        self.quotes = []
        self.results = {}
        self.calls = []

    # ------------------------------------------------------------ the filter
    def match(self, r, must) -> bool:
        for k, v in must.items():
            if k == "properties" and r["uuid"] not in v:
                return False
            if k == "any_lists" and not set(r["lists"]) & set(v):
                return False
            if k == "any_tags" and not set(r["tags"]) & set(v):
                return False
            if k == "any_structure_type" and r["structure"] not in v:
                return False
            if k == "visual_distress_score":
                s = r["visual_distress_score"]
                if s is None or (v[0] is not None and s < v[0]) or (v[1] is not None and s > v[1]):
                    return False
            if k == "last_visual_distress_date":
                d = r["analysed"]
                if d is None or d < v[0] or d > v[1]:
                    return False
            if k == "created" and not (v[0] <= r["created"] <= v[1]):
                return False
            if k == "search" and not r["address"]["street"].lower().startswith(v.split(":", 1)[1].lower()):
                return False
            if k == "must_not" and self.match(r, v):
                return False
        return True

    def transport(self, method, path, body, headers):
        self.calls.append((method, path, json.loads(json.dumps(body)) if body is not None else None))
        base = path.split("?")[0]
        if base == "/api/internal/property/" and headers.get("x-http-method-override") == "GET":
            must = body["query"]["must"]
            if not must:
                raise vd.ApiError(400, method, path, '{"must":{"non_field_errors":["Filter can\'t be empty."]}}')
            rows = [r for r in self.records if self.match(r, must)]
            if body.get("ordering") == "-visual_distress_score":
                rows.sort(key=lambda r: -(r["visual_distress_score"] or -1))
            off, lim = body.get("offset", 0), body.get("limit", 250)
            if off + lim > 10000:
                raise vd.ApiError(400, method, path, "Can't fetch more than 10000 items!")
            out = [{"uuid": r["uuid"], "dataflik_id": r["dataflik_id"], "visual_distress_score": r["visual_distress_score"],
                    "address": r["address"], "investor_score": 50, "has_phones": True} for r in rows[off:off + lim]]
            return {"count": len(rows), "results": out}
        if base == "/api/internal/list/":
            return {"results": self.lists}
        if base == "/api/internal/tag/":
            return {"results": self.tags}
        if base == "/api/internal/filter-preset-folder/":
            return {"results": [{"uuid": "F-1", "title": "Folder"}]}
        if base == "/api/internal/filter-preset-folder/F-1/filter-preset/":
            return {"results": [{"uuid": "P-1", "title": "Mailed a while ago",
                                 "filters": {"must": {"any_lists": ["L-1"], "last_direct_mailed": ["36-months", "month"],
                                                      "_ui": {"x": 1}}}}]}
        if base == vd.RUN_PATH:
            ids = body["query"]["must"]["properties"]
            n = sum(1 for r in self.records if r["uuid"] in ids)
            if body.get("estimate"):
                self.quotes.append(body)
                return {"cost": round(self.price * n, 2), "number_of_records": n, "cost_per_record": self.price,
                        "balance": 10.0, "estimated_seconds": 420}
            if body.get("dry_run"):
                return {"count": n, "dry_run": True}
            if self.refuse_first_run and not self.runs:
                self.runs.append("refused")
                code, payload = self.refuse_first_run
                raise vd.ApiError(code, method, path, json.dumps(payload))
            if body.get("expected_count") != n:
                raise vd.ApiError(409, method, path, json.dumps({"code": "expected_count_mismatch", "detail": "x"}))
            self.runs.append(body)
            act = {"uuid": "A-%d" % len(self.runs), "type": "visual_distress", "status": "complete", "total": n,
                   "processed": n, "created": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                   "meta": {"total_properties": n, "properties_scored": n, "no_results": 0, "wrong_property_type": 0,
                            "final_cost": round(self.price * n, 2)}}
            self.activities.insert(0, act)
            for r in self.records:
                if r["uuid"] in ids:
                    r["analysed"] = TODAY.isoformat()
                    r["visual_distress_score"] = 50
            return {"cost": round(self.price * n, 2), "number_of_records": n, "cost_per_record": self.price,
                    "balance": 10.0, "estimated_seconds": 420}
        if base == "/api/internal/activity/":
            return {"count": len(self.activities), "results": self.activities}
        if base.endswith("/visual-distress-results/"):
            u = base.split("/")[4]
            if u in self.results:
                return self.results[u]
            raise vd.ApiError(404, method, path, '{"detail":"No Visual Distress result for this record."}')
        if base.startswith("/api/internal/property/"):
            u = base.split("/")[4]
            r = next(x for x in self.records if x["uuid"] == u)
            return {"uuid": u, "visual_distress_score": r["visual_distress_score"], "address": r["address"]}
        raise AssertionError("unexpected call %s %s" % (method, path))


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(vd, "OUT", tmp_path / "vd")
    return tmp_path / "vd"


def client(fake) -> vd.Client:
    return vd.Client(key="test", transport=fake.transport, min_gap=0, sleep=lambda s: None)


def test_titles_resolve_to_ids_and_single_family_is_the_default():
    fake = FakeDS()
    must = vd.Selection(lists=["demo list"], tags=["Demo"]).must(client(fake))
    assert must["any_lists"] == ["L-1"], "a list title matches ignoring case"
    assert must["any_tags"] == ["T-1"], "a tag title matches exactly: 'Demo' is not 'demo'"
    assert must["any_structure_type"] == ["Single Family Residential"]
    assert "any_structure_type" not in vd.Selection(lists=["Demo List"], single_family=False).must(client(fake))


def test_every_record_with_any_type_is_the_clean_tab_never_an_empty_filter():
    must = vd.Selection(every=True, single_family=False).must(client(FakeDS()))
    assert must == {"property_type": "clean"}


def test_unknown_titles_and_an_empty_selection_are_refused():
    with pytest.raises(vd.Refused):
        vd.Selection(lists=["Nope"]).must(client(FakeDS()))
    with pytest.raises(vd.Refused):
        vd.plan(client(FakeDS()), vd.Selection())


def test_preset_windows_become_dates_and_the_preset_shape_is_flattened():
    fake = FakeDS()
    must = vd.Selection(preset="Mailed a while ago").must(client(fake))
    assert must["any_lists"] == ["L-1"]
    assert "_ui" not in must
    lo, hi = must["last_direct_mailed"]
    assert len(lo) == 10 and len(hi) == 10 and lo < hi, must["last_direct_mailed"]


def test_resolve_windows_counts_back_from_the_second_point():
    got = vd.resolve_windows({"x": ["36-months", "month"], "y": ["a", "b"]}, today=date(2026, 11, 30))
    assert got["x"] == ["2023-10-30", "2026-10-30"]
    assert got["y"] == ["a", "b"], "a two-word list that is not a time window is left alone"


def test_plan_leaves_out_records_analysed_recently_and_not_houses():
    fake = FakeDS()
    fake.records[0]["analysed"] = TODAY.isoformat()
    fake.records[0]["visual_distress_score"] = 80
    fake.records[1]["analysed"] = (TODAY - timedelta(days=500)).isoformat()   # old: scored again
    p = vd.plan(client(fake), vd.Selection(lists=["Demo List"]))
    assert _u(1) not in p["send"], "analysed today: never paid for twice"
    assert _u(2) in p["send"], "analysed 500 days ago: past the 365-day window"
    assert _u(10) not in p["send"] and _u(20) not in p["send"], "condos are left out by default"
    assert p["records"] == 18 and p["analysed_recently"] == 1


def _crowd(n: int, hours: int) -> FakeDS:
    """n records on one list, created across `hours` hours from 2026-03-01."""
    fake = FakeDS(n=n)
    base = datetime(2026, 3, 1)
    for i, r in enumerate(fake.records):
        r["structure"] = "Single Family Residential"
        r["lists"] = ["L-1"]
        r["created"] = (base + timedelta(minutes=(i * 60 * hours) // n)).isoformat(timespec="seconds")
    return fake


def test_a_selection_past_ten_thousand_is_read_in_time_slices():
    fake = _crowd(10300, hours=24 * 20)
    p = vd.plan(client(fake), vd.Selection(lists=["Demo List"]))
    assert p["records"] == 10300 and len(set(p["send"])) == 10300, "every record, none twice, none missing"
    sliced = [c for c in fake.calls if c[2] and "created" in (c[2].get("query") or {}).get("must", {})]
    assert sliced, "the search was sliced by created time"


def test_more_than_ten_thousand_at_one_instant_is_refused_not_quoted_short():
    fake = _crowd(10050, hours=0)          # one instant: no slice can split it
    with pytest.raises(vd.Refused) as e:
        vd.plan(client(fake), vd.Selection(lists=["Demo List"]))
    assert "same hour" in str(e.value)


def test_jobs_are_even_and_never_over_a_thousand():
    ids = [_u(i) for i in range(2934)]
    jobs = vd.batches(ids)
    assert [len(j) for j in jobs] == [978, 978, 978]
    assert sum(len(j) for j in jobs) == 2934
    assert vd.batches([]) == []


def test_a_quote_sends_estimate_and_dry_run_and_charges_nothing(out):
    fake = FakeDS(price=0.02)
    q = vd.phase_quote(client(fake), vd.Selection(lists=["Demo List"]), say=lambda *a: None)
    assert fake.quotes and all(b["estimate"] is True and b["dry_run"] is True for b in fake.quotes)
    assert fake.runs == [], "a quote never starts a run"
    assert q["to_score"] == 18 and q["cost"] == 0.36


def test_a_quote_that_counts_fewer_records_than_a_job_holds_refuses_the_run():
    fake = FakeDS()
    p = {"send": [_u(1), "00000000-0000-4000-8000-999999999999"]}
    with pytest.raises(vd.Refused):
        vd.quote_plan(client(fake), p)


def test_the_gates_need_the_exact_count_and_a_spending_cap_above_zero():
    free = {"records": 18, "cost": 0.0}
    paid = {"records": 18, "cost": 0.36}
    with pytest.raises(vd.Refused):
        vd.check_run(free, None, None)
    with pytest.raises(vd.Refused):
        vd.check_run(free, 17, None)
    vd.check_run(free, 18, None)
    with pytest.raises(vd.Refused):
        vd.check_run(paid, 18, None)
    with pytest.raises(vd.Refused):
        vd.check_run(paid, 18, 0.35)
    vd.check_run(paid, 18, 0.36)


def test_a_run_carries_expected_count_writes_the_ledger_first_and_finds_its_activity(out):
    fake = FakeDS()
    got = vd.phase_run(client(fake), vd.Selection(lists=["Demo List"]), approve=18, max_usd=None,
                       tags=["Visual Distress Test"], say=lambda *a: None)
    run = fake.runs[0]
    assert run["expected_count"] == 18 and len(run["query"]["must"]["properties"]) == 18
    assert run["tags"] == ["Visual Distress Test"]
    assert "select_all" not in run, "explicit records, never the whole account"
    book = json.loads((out / "ledger.json").read_text())
    assert book["jobs"][0]["activity"] == "A-1" and book["jobs"][0]["status"] == "complete"
    assert got["jobs"][0]["meta"]["properties_scored"] == 18
    again = vd.phase_run(client(fake), vd.Selection(lists=["Demo List"]), approve=0, max_usd=None, say=lambda *a: None)
    assert again["to_score"] == 0 and len(fake.runs) == 1, "a second run sends nothing already analysed"


def test_a_run_waits_out_a_duplicate_task_and_refuses_anything_else(out):
    fake = FakeDS(refuse_first_run=(409, {"code": "duplicate_task", "detail": "busy"}))
    vd.phase_run(client(fake), vd.Selection(lists=["Demo List"]), approve=18, max_usd=None, say=lambda *a: None)
    assert fake.runs[0] == "refused" and isinstance(fake.runs[1], dict)
    fake2 = FakeDS(refuse_first_run=(400, {"code": "too_many_items", "detail": "big"}))
    with pytest.raises(vd.Refused):
        vd.phase_run(client(fake2), vd.Selection(lists=["Demo List"]), approve=18, max_usd=None, say=lambda *a: None)
    book = json.loads((out / "ledger.json").read_text())
    assert book["jobs"][-1]["status"] == "refused"


def test_collect_sorts_in_the_body_and_a_404_is_no_full_result(out):
    fake = FakeDS()
    for i, s in ((1, 95), (2, 40), (3, 70)):
        fake.records[i - 1]["visual_distress_score"] = s
        fake.records[i - 1]["analysed"] = TODAY.isoformat()
    fake.results[_u(1)] = {"score": 95, "score_version": "20260921", "pano_id": "p1", "photo_date": "2016-05-01",
                           "result": {"photo_quality_score": 40, "house_visible_score": 90, "status": "scored",
                                      "bad_roof_score": 88, "abandoned_score": 91, "overgrown_score": 20,
                                      "distress_explanation": "Roof and yard look neglected."}}
    vd.phase_collect(client(fake), None, full=10, say=lambda *a: None)
    searches = [c for c in fake.calls if c[1] == vd.SEARCH_PATH and c[2] and "ordering" in c[2]]
    assert searches and searches[0][2]["ordering"] == "-visual_distress_score"
    assert "?" not in searches[0][1], "ordering in the query string drops the filter"
    rows = json.loads((out / "scores.json").read_text())["rows"]
    assert [r["score"] for r in rows] == [95, 70, 40]
    top = rows[0]
    assert vd.flags(top["full"]) == ["poor photo", "photo %d years old" % int(vd.photo_age_years(top["full"]))]
    assert vd.reasons(top["full"]) == ["Looks abandoned", "Roof"]
    assert rows[1]["full"] is None


def test_the_report_writes_a_csv_with_links(out):
    fake = FakeDS()
    fake.records[0]["visual_distress_score"] = 88
    fake.results[_u(1)] = {"score": 88, "pano_id": "p1", "photo_date": "2025-06-01", "score_version": "20260921",
                           "result": {"photo_quality_score": 99, "house_visible_score": 99, "status": "scored"}}
    vd.phase_collect(client(fake), None, full=5, say=lambda *a: None)
    s = vd.phase_report(None, say=lambda *a: None)
    text = Path(s["csv"]).read_text(encoding="utf-8")
    assert "records/properties/%s" % _u(1) in text
    assert vd.PANO_LINK % "p1" in text
    assert s["bands"]["Visibly distressed"] == 1


def test_one_record_by_its_street():
    fake = FakeDS()
    fake.records[2]["visual_distress_score"] = 61
    got = vd.phase_record(client(fake), address="3 Example St, Testville", say=lambda *a: None)
    assert got["uuid"] == _u(3) and got["band"] == "Worn" and got["full"] is None


def test_bands_and_percentiles():
    assert [vd.band(s) for s in (100, 80, 79, 60, 59, 40, 39, 0)] == [
        "Visibly distressed", "Visibly distressed", "Worn", "Worn", "Some wear", "Some wear", "Kept up", "Kept up"]
    assert vd.pct([1, 2, 3, 4, 5], 0.5) == 3 and vd.pct([], 0.5) is None


def test_a_missing_key_is_refused_with_where_to_get_one(monkeypatch):
    monkeypatch.delenv("REISIFT_API_KEY", raising=False)
    with pytest.raises(vd.Refused) as e:
        vd.Client(key="")
    assert "Open API" in str(e.value)


def test_429_waits_on_the_servers_hint_and_a_write_is_never_retried_on_a_dropped_connection():
    waits = []
    calls = {"n": 0}

    def flaky(method, path, body, headers):
        calls["n"] += 1
        if calls["n"] == 1:
            raise vd.ApiError(429, method, path, "Request was throttled. Expected available in 7 seconds.")
        return {"ok": True}

    c = vd.Client(key="k", transport=flaky, min_gap=0, sleep=waits.append)
    assert c.call("/x") == {"ok": True} and waits == [8]

    def drop(method, path, body, headers):
        raise ConnectionResetError("reset")

    w = vd.Client(key="k", transport=drop, min_gap=0, sleep=lambda s: None)
    with pytest.raises(OSError):
        w.call(vd.RUN_PATH, "POST", {"query": {}})


def test_the_module_text_keeps_the_house_rules():
    text = (SRC / "visual_distress_api.py").read_text(encoding="utf-8")
    assert "\x08" not in text
    assert chr(0x2014) not in text and chr(0x2013) not in text   # no em or en dash
    assert "DATASIFT_PASSWORD" not in text and "api/token" not in text, "the Open API key only"
