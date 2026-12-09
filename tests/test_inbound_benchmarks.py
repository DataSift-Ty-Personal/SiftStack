"""What's normal (inbound/benchmarks.py), the monthly budget in whole Meta micro setups (budget_plan), the cohort
read (inbound/roi.py), the scoreboard's new lines (inbound_nova) and the doctor's conversion and audience lines.
Zero network: every path is a temp folder, the CRM is a fake, the other builders' modules are pinned where a
test reads them, and every person, street and number is invented (numbers on the 555 exchange)."""
import hashlib
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

NOW = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)          # Monday 10:00am Eastern
ENV = ("INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "INBOUND_HOOK_SECRET", "REISIFT_API_KEY", "ANTHROPIC_API_KEY",
       "INBOUND_GOOGLE_UPLOAD")
ADS = {"average_fee": 12000, "target_cost_per_contract": 3000}
EMPTY = {"total": {}, "channels": {}}
SIZING = {"county": "Knox County", "sample": 142, "readable": 130,
          "shares": {"inherited": 0.30, "landlord": 0.22, "repairs": 0.18, "vacant": 0.10}}


@pytest.fixture()
def box(tmp_path, monkeypatch):
    """The agents database, the runs folder and the inbound history in a temp folder, Slack quiet."""
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("INBOUND_DATA_DIR", str(tmp_path / "inbound"))
    monkeypatch.setenv("AGENTS_DATA_DIR", str(tmp_path))
    from agents import config, store
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "agents.db")
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(config, "SLACK_VOICE", "plain")
    monkeypatch.setattr(config, "SLACK_LAYOUT", "classic")
    monkeypatch.setattr(config, "MODE", "dry")
    monkeypatch.setattr(config, "LIVE_STAGES", frozenset())
    store.init()
    return tmp_path


@pytest.fixture()
def no_avatars(monkeypatch):
    """The fallback avatar ids, names and order, whether or not the avatars module is on this machine."""
    from agents.autopilot import inbound_nova
    monkeypatch.setattr(inbound_nova, "_avatars_module", lambda: None)
    monkeypatch.setattr(inbound_nova, "load_sizing", lambda: None)


# ---------------------------------------------------------------------- the ranges
def test_ranges_are_whole_ordered_and_clean():
    from inbound import benchmarks as b
    assert b.AS_OF == "2026-12-04" and b.MARKETS == ("small", "mid", "metro")
    assert b.CAVEAT == ("industry figures (agency and vendor data, 2021 to 2026), directional; replace with your own "
                        "after 20 leads")
    assert b.problems() == [] and set(b.RANGES) == set(b.MARKETS)
    for market in b.MARKETS:
        assert set(b.RANGES[market]) == set(b.METRICS), market
        for metric, r in b.RANGES[market].items():
            assert {"low", "high", "unit", "say", "kind"} <= set(r), metric
            assert r["kind"] in ("industry", "derived", "assumed") and r["unit"] in ("usd", "pct", "count", "minutes")
            assert r["low"] is not None or r["high"] is not None, metric
            if r["low"] is not None and r["high"] is not None:
                assert r["low"] < r["high"], (market, metric)


def test_mid_market_holds_the_figures_as_given():
    from inbound import benchmarks as b

    def pair(m):
        r = b.get(m)
        return r["low"], r["high"]
    assert pair("google_cpc") == (15, 40) and pair("google_ctr") == (4, 7) and pair("google_click_to_lead") == (10, 20)
    assert pair("google_cpl") == (150, 280) and pair("meta_cpl") == (40, 100) and pair("meta_link_ctr") == (0.7, None)
    assert pair("google_leads_per_contract") == (10, 15) and pair("meta_leads_per_contract") == (20, 30)
    assert pair("google_spend_per_contract") == (2100, 3100) and pair("meta_spend_per_contract") == (1000, 5000)
    assert b.get("meta_spend_per_contract")["plan"] == 2500
    assert pair("qualified_rate_google") == (40, None) and pair("qualified_rate_meta") == (20, None)
    assert pair("lead_to_appointment_google") == (25, 35) and pair("lead_to_appointment_meta") == (10, 20)
    assert b.get("cost_per_appointment_google")["plan"] == 800 and b.get("cost_per_appointment_meta")["plan"] == 500
    assert pair("spend_per_contract") == (None, 3500) and pair("spend_per_closed_deal") == (None, 4500)
    assert pair("junk_share_max") == (None, 15) and pair("speed_to_dial_minutes") == (None, 5)
    assert pair("contact_48h") == (60, None) and pair("stage_uploads_24h") == (95, None)
    kinds = {m: b.get(m)["kind"] for m in b.METRICS}
    assert kinds["google_ctr"] == kinds["meta_cpl"] == kinds["google_leads_per_contract"] == "industry"
    assert kinds["google_cpl"] == kinds["google_cpc"] == kinds["junk_share_max"] == "assumed"
    assert kinds["google_spend_per_contract"] == kinds["spend_per_contract"] == kinds["cost_per_appointment_meta"] == "derived"


def test_small_and_metro_move_the_google_costs_only():
    from inbound import benchmarks as b

    def mid_of(market, m):
        r = b.get(m, market)
        lo = r["low"] if r["low"] is not None else 0
        return (lo + r["high"]) / 2.0
    for m in ("google_cpc", "google_cpl", "google_spend_per_contract", "cost_per_appointment_google",
              "spend_per_contract", "spend_per_closed_deal"):
        assert mid_of("small", m) < mid_of("mid", m) < mid_of("metro", m), m
    for m in ("meta_cpl", "qualified_rate_google", "lead_to_appointment_meta", "junk_share_max", "google_ctr"):
        assert b.get(m, "small") == dict(b.get(m, "mid"), market="small"), m
    assert b.get("google_spend_per_contract", "metro")["kind"] == "derived"
    assert b.get("google_cpc", "metro")["kind"] == "industry" and (b.get("google_cpc", "metro")["low"], b.get(
        "google_cpc", "metro")["high"]) == (30, 100)
    assert b.by_market("google_cpl") and not b.by_market("meta_cpl")


def test_get_copies_and_unknowns():
    from inbound import benchmarks as b
    r = b.get("google_cpl")
    r["low"] = 1
    assert b.get("google_cpl")["low"] == 150
    assert b.get("nonsense") is None and b.get("google_cpl", "atlantis") == b.get("google_cpl", "mid")


def test_market_for_reads_the_profile():
    from inbound import benchmarks as b
    assert b.market_for(None) == "mid" and b.market_for({}) == "mid" and b.market_for({"ads": {}}) == "mid"
    assert b.market_for({"ads": {"market_size": "metro"}}) == "metro"
    assert b.market_for({"ads": {"market_size": "Small"}}) == "small"
    assert b.market_for({"ads": {"market_size": "mid-size"}}) == "mid"
    assert b.market_for({"ads": {"market_size": "large"}}) == "metro"
    assert b.market_for({"ads": {"market_size": "something else"}}) == "mid"
    assert "mid-size" in b.market_words("mid") and b.market_words("nonsense") == b.market_words("mid")


def test_range_text_and_fmt():
    from inbound import benchmarks as b
    assert b.range_text("google_cpl") == "$150 to $280" and b.range_text("google_cpc", "metro") == "$30 to $100"
    assert b.range_text("qualified_rate_google") == "40% or more" and b.range_text("junk_share_max") == "15% or less"
    assert b.range_text("speed_to_dial_minutes") == "5 minutes or less" and b.range_text("meta_link_ctr") == "0.7% or more"
    assert b.range_text("nonsense") == ""
    assert b.fmt(312, "usd") == "$312" and b.fmt(24.5, "usd") == "$24.50" and b.fmt(2500, "usd") == "$2,500"
    assert b.fmt(3.14, "pct") == "3.1%" and b.fmt(33.333, "pct") == "33%" and b.fmt(12.5, "pct") == "13%"
    assert b.fmt(0.7, "pct") == "0.7%" and b.fmt(40, "pct") == "40%"
    assert b.fmt(1, "minutes") == "1 minute" and b.fmt(12, "minutes") == "12 minutes" and b.fmt(150, "minutes") == "2.5 hours"


# ---------------------------------------------------------------------- judging a number
def test_judge_low_normal_high():
    from inbound import benchmarks as b
    assert b.judge("google_cpl", 312) == (
        "high", "$312 a Google lead is above the normal $150 to $280 for a market this size")
    low = b.judge("google_cpl", 120)
    assert low[0] == "low" and low[1] == "$120 a Google lead is below the normal $150 to $280 for a market this size"
    assert b.judge("google_cpl", 200) == (
        "normal", "$200 a Google lead is inside the normal $150 to $280 for a market this size")
    assert b.judge("google_cpl", 150)[0] == "normal" and b.judge("google_cpl", 280)[0] == "normal"
    assert b.judge("google_cpl", 312, "metro")[0] == "normal"
    assert b.judge("meta_cpl", 120) == ("high", "$120 a Meta lead is above the normal $40 to $100")
    assert b.good("google_cpl", "low") is True and b.good("google_cpl", "high") is False
    assert b.good("qualified_rate_google", "low") is False and b.good("google_cpl", "normal") is None


def test_judge_a_minimum_only_and_a_maximum_only_figure():
    from inbound import benchmarks as b
    assert b.judge("qualified_rate_google", 55) == ("normal", "A Google qualified rate of 55% meets the normal 40% or more")
    assert b.judge("qualified_rate_google", 30) == ("low", "A Google qualified rate of 30% is below the normal 40% or more")
    assert b.judge("qualified_rate_google", 99)[0] == "normal"          # a minimum is never "high"
    assert b.judge("junk_share_max", 10) == ("normal", "A junk share of 10% is within the normal 15% or less")
    assert b.judge("junk_share_max", 25)[0] == "high" and b.judge("junk_share_max", 0)[0] == "normal"
    assert b.judge("speed_to_dial_minutes", 12) == (
        "high", "A median of 12 minutes to the first dial is above the normal 5 minutes or less")
    assert b.judge("meta_link_ctr", 0.5) == ("low", "A Meta link click rate of 0.5% is below the normal 0.7% or more")


def test_judge_unknowns():
    from inbound import benchmarks as b
    assert b.judge("nonsense", 5)[0] == "unknown"
    for bad in (None, "abc", float("nan"), True):
        assert b.judge("google_cpl", bad)[0] == "unknown", bad


def test_profit_share():
    from inbound import benchmarks as b
    assert b.profit_share(3000, 15000)[0] == "normal" and "20%" in b.profit_share(3000, 15000)[1]
    high = b.profit_share(4500, 15000)
    assert high[0] == "high" and high[1].startswith("$4,500 of ad spend a closed deal is 30% of a $15,000 gross profit")
    assert b.profit_share(100, 0)[0] == "unknown" and b.profit_share(None, 15000)[0] == "unknown"


# ---------------------------------------------------------------------- what a month should buy
def test_expected_at_three_thousand():
    from inbound import benchmarks as b
    e = b.expected({"google_search": 2250, "meta": 750})
    g, m, t = e["google_search"], e["meta"], e["total"]
    assert 60 <= g["clicks"][0] <= 70 and 100 <= g["clicks"][1] <= 115            # about 65 to 110 clicks
    assert 7 <= g["leads"][0] <= 9 and 16 <= g["leads"][1] <= 20                   # about 8 to 18 Google leads
    assert 9 <= m["leads"][0] <= 11 and 17 <= m["leads"][1] <= 26                  # about 10 to 25 Meta leads
    assert 0.7 <= t["contracts"][0] <= 1.2 and 1.6 <= t["contracts"][1] <= 2.4     # about 1 to 2 contracts
    assert m["clicks"] is None and t["clicks"] == g["clicks"]
    for k in ("leads", "qualified", "appointments", "contracts"):
        assert abs(t[k][0] - (g[k][0] + m[k][0])) <= 0.11 and t[k][0] <= t[k][1], k
    assert t["qualified"][1] < t["leads"][1] and t["appointments"][1] < t["leads"][1]


def test_expected_at_ten_thousand_and_its_inputs():
    from inbound import benchmarks as b
    e = b.expected({"google_search": 7500, "meta": 2500})
    assert 50 <= e["total"]["leads"][0] <= 70 and 110 <= e["total"]["leads"][1] <= 150      # about 60 to 140 leads
    assert 2.5 <= e["total"]["contracts"][0] <= 3.5 and 5 <= e["total"]["contracts"][1] <= 7  # about 3 to 6 contracts
    assert b.expected({"google": 7500, "meta": 2500}) == e
    zero = b.expected({})
    assert zero["total"]["leads"] == (0.0, 0.0) and zero["google_search"]["clicks"] == (0.0, 0.0)
    assert b.expected({"google_search": -50, "meta": "lots"})["total"]["leads"] == (0.0, 0.0)
    mid, metro, small = (b.expected({"google_search": 5000}, m)["google_search"]["clicks"] for m in ("mid", "metro", "small"))
    assert metro[1] < mid[1] < small[1]


# ---------------------------------------------------------------------- the budget in whole micro setups
def _row(p, word):
    return next(x for x in p["rows"] if x["bucket"].startswith(word))


def _text(p):
    from agents.workflows import budget_plan
    return "\n".join(budget_plan.plan_lines(p, ADS))


def test_budget_three_thousand_sends_meta_to_google(no_avatars):
    from agents.workflows import budget_plan
    p = budget_plan.make_plan(3000, ADS, EMPTY, profile={"ads": ADS}, sizing=None)
    assert p["meta_setups"] == 0 and _row(p, "Meta")["monthly"] == 0 and _row(p, "Google")["monthly"] == 2100
    assert sum(x["monthly"] for x in p["rows"]) == 3000 and p["meta_unit"] == 1520.0
    text = _text(p)
    assert "under one micro setup (one ad set at $50 a day, $1,520 a month), so it goes to Google search" in text
    assert "What to expect a month. Google search at $2,100 a month: 62 to 99 clicks, 8 to 17 leads" in text
    assert "contracts." in text and "Meta at" not in text and "Together:" not in text
    assert "planning ranges for a market this size" in text and "replace with your own after 20 leads" in text
    assert p["expected"]["meta"]["leads"] == (0.0, 0.0) and p["expected"]["google_search"]["leads"][0] > 5


def test_budget_five_thousand_starts_one_setup_and_warns_on_google(no_avatars):
    from agents.workflows import budget_plan
    p = budget_plan.make_plan(5000, ADS, EMPTY, profile={"ads": ADS}, sizing=None)
    assert p["meta_setups"] == 1 and _row(p, "Meta")["monthly"] == 1520 and _row(p, "Google")["monthly"] == 1980
    assert p["meta_setups_why"].startswith("the first setup") and sum(x["monthly"] for x in p["rows"]) == 5000
    text = _text(p)
    assert "Meta: 1 micro setup at $50 a day ($1,520 a month), starting on Inherited house" in text
    assert "Meta's share was $750, so the $770 comes from Google search" in text
    assert "Google search at $1,980 is under the $2,000 a month the profile sets as its floor (ads.google_min)" in text
    assert _row(p, "Meta")["detail"] == "1 micro setup at $50 a day"


def test_budget_ten_and_twenty_thousand(no_avatars):
    from agents.workflows import budget_plan
    p = budget_plan.make_plan(10000, ADS, EMPTY, profile={"ads": ADS}, sizing=None)
    assert p["meta_setups"] == 1 and [x["monthly"] for x in p["rows"]] == [5480, 2000, 1520, 1000]
    text = _text(p)
    assert "ads.google_min" not in text and "Google search at $5,480 a month: " in text
    assert "Meta at $1,520 a month: 20 to 38 leads, " in text and "Together: " in text
    t = p["expected"]["total"]
    assert t["leads"][0] < t["leads"][1] and t["contracts"][0] > 1
    big = budget_plan.make_plan(20000, ADS, EMPTY, profile={"ads": ADS}, sizing=None)
    assert big["meta_setups"] == 2 and _row(big, "Meta")["monthly"] == 3040 and sum(x["monthly"] for x in big["rows"]) == 20000


def test_budget_owner_setups_win(no_avatars):
    from agents.workflows import budget_plan
    p = budget_plan.make_plan(12000, ADS, EMPTY, meta_setups=3, profile={"ads": ADS}, sizing=SIZING)
    assert p["meta_setups"] == 3 and [x["monthly"] for x in p["rows"]] == [3840, 2400, 4560, 1200]
    text = _text(p)
    assert ("Meta: 3 micro setups at $50 a day ($4,560 a month) by your number, starting on Inherited house, Rental with "
            "tenants and a control ad with no callout (ranked from 130 investor purchases in Knox County)") in text
    capped = budget_plan.make_plan(3000, ADS, EMPTY, meta_setups=2, profile={"ads": ADS}, sizing=None)
    assert capped["meta_setups"] == 1 and _row(capped, "Google")["monthly"] == 580
    ctext = _text(capped)
    assert "the most a $3,000 budget holds (you asked for 2)" in ctext and "Google search at $580 is under" in ctext
    none = budget_plan.make_plan(10000, ADS, EMPTY, meta_setups=0, profile={"ads": ADS}, sizing=None)
    assert none["meta_setups"] == 0 and _row(none, "Google")["monthly"] == 7000
    assert "Meta: none, by your number (meta_setups 0)" in _text(none)
    tiny = budget_plan.make_plan(1000, ADS, EMPTY, meta_setups=1, profile={"ads": ADS}, sizing=None)
    assert tiny["meta_setups"] == 0 and "more than the whole $1,000 budget" in _text(tiny)


def test_budget_measured_numbers_and_profile_settings(no_avatars):
    from agents.workflows import budget_plan
    halved = {"total": {"leads": 40, "contract": 2, "closed": 1}, "channels": {
        "meta": {"leads": 30, "contract": 0, "closed": 0, "spend": 3000.0},
        "google_ads": {"leads": 10, "contract": 2, "closed": 1, "spend": 4000.0}}}
    p = budget_plan.make_plan(6000, ADS, halved, profile={"ads": ADS}, sizing=None)
    assert p["meta_setups"] == 0 and "its own numbers halved its share" in _text(p)
    later = dict(ADS, meta_min_total=8000, google_min=1500)
    q = budget_plan.make_plan(5000, later, EMPTY, profile={"ads": later}, sizing=None)
    assert q["meta_setups"] == 0 and q["meta_min_total"] == 8000 and "Meta starts at $8,000 a month" in _text(q)
    floor = budget_plan.make_plan(5000, dict(ADS, google_min=1500), EMPTY, profile={"ads": dict(ADS, google_min=1500)},
                                  sizing=None)
    assert floor["meta_setups"] == 1 and "ads.google_min" not in _text(floor)
    sixty = {"ads": dict(ADS, meta_micro_daily=60)}
    s = budget_plan.make_plan(10000, sixty["ads"], EMPTY, profile=sixty, sizing=None)
    assert s["micro_daily"] == 60 and s["meta_unit"] == 1824.0 and _row(s, "Meta")["monthly"] == 1824
    own = {"total": {"leads": 25, "contract": 2, "closed": 1}, "channels": {
        "google_ads": {"leads": 25, "contract": 2, "closed": 1, "qualified": 10, "appointment": 6, "spend": 5000.0}}}
    o = budget_plan.make_plan(10000, ADS, own, profile={"ads": ADS}, sizing=None)
    g = o["expected"]["google_search"]
    assert g["from"] == "own" and g["cpl"] == 200.0 and g["leads"][0] == g["leads"][1]
    assert "at your own $200 a lead" in _text(o) and o["expected"]["meta"]["from"] == "planning"
    assert g["qualified"][0] == round(g["usd"] / 200 * 10 / 25, 1)               # the channel's own qualified share
    bare = {"total": {"leads": 25}, "channels": {"google_ads": {"leads": 25, "spend": 5000.0}}}
    gb = budget_plan.make_plan(10000, ADS, bare, profile={"ads": ADS}, sizing=None)["expected"]["google_search"]
    assert gb["from"] == "own" and abs(gb["qualified"][0] - gb["usd"] / 200 * 0.40) <= 0.06    # filled at the planning rate
    assert abs(gb["contracts"][0] - gb["usd"] / 200 / 15) <= 0.06


def test_setups_reads_the_owner_number():
    from agents.workflows import budget_plan
    assert budget_plan.setups("2") == 2 and budget_plan.setups("two") == 2 and budget_plan.setups("3 setups") == 3
    assert budget_plan.setups("none") == 0 and budget_plan.setups("0") == 0
    assert budget_plan.setups("") is None and budget_plan.setups(None) is None and budget_plan.setups("lots") is None


def test_budget_names_the_avatars_from_the_seller_seed(monkeypatch, no_avatars):
    from agents.autopilot import inbound_nova
    from agents.workflows import budget_plan
    monkeypatch.setattr(inbound_nova, "load_sizing", lambda: dict(SIZING, shares={"vacant": 0.4, "repairs": 0.3}))
    p = budget_plan.make_plan(20000, ADS, EMPTY, profile={"ads": ADS})          # sizing read from the seller seed
    assert p["avatars"]["names"] == ["Empty house", "Needs work"] and "ranked from 130 investor purchases" in p["avatars"]["note"]
    d = budget_plan.make_plan(10000, ADS, EMPTY, profile={"ads": ADS}, sizing=None)
    assert d["avatars"]["names"] == ["Inherited house"] and d["avatars"]["note"].startswith("the default order")
    assert budget_plan.make_plan(3000, ADS, EMPTY, profile={"ads": ADS}, sizing=None)["avatars"]["names"] == []


def test_budget_uses_the_avatars_module_when_present(monkeypatch):
    from agents.autopilot import inbound_nova
    from agents.workflows import budget_plan
    fake = SimpleNamespace(ranked=lambda sizing: ["moving", "listed", "vacant"],
                           names=lambda: {"moving": "Moving on", "listed": "Didn't sell", "vacant": "Empty house",
                                          "general": "General"},
                           avatar_for_group=lambda name: "general")
    monkeypatch.setattr(inbound_nova, "_avatars_module", lambda: fake)
    p = budget_plan.make_plan(20000, ADS, EMPTY, profile={"ads": ADS}, sizing=None)
    assert p["avatars"]["names"] == ["Moving on", "Didn't sell"]

    def broken(sizing=None):
        raise RuntimeError("mid-edit")
    monkeypatch.setattr(inbound_nova, "_avatars_module", lambda: SimpleNamespace(ranked=broken, names=broken))
    q = budget_plan.make_plan(20000, ADS, EMPTY, profile={"ads": ADS}, sizing=None)
    assert q["avatars"]["names"] == ["Inherited house", "Needs work"]


def test_budget_stage_rates_from_the_profile():
    from agents.workflows import budget_plan
    rates, src = budget_plan.stage_rates({"stage_close_rates": {"qualified": 10, "appointment": 0.25}})
    assert src == "from the profile" and rates["qualified"] == 0.10 and rates["appointment"] == 0.25
    assert rates["contract"] == budget_plan.CLOSE_RATES["contract"]
    base, said = budget_plan.stage_rates({})
    assert said == "the default close rates" and base["qualified"] > 0


# ---------------------------------------------------------------------- the cohort read
def _leads():
    july = "2026-07-%02dT15:00:00Z"
    return ([{"received_at": july % 3, "stage": "under_contract", "channel": "google_ads"},
             {"received_at": july % 9, "stage": "closed", "channel": "google_ads", "fee": 15000},
             {"received_at": july % 14, "stage": "Hot Lead", "channel": "meta"},
             {"received_at": july % 20, "stage": "new lead", "channel": "meta"},
             {"received_at": "2026-11-04T15:00:00Z", "stage": "appointment", "channel": "google_ads"}])


def test_is_qualified_and_the_rollup_counts():
    from inbound import roi
    for s in ("Hot Lead", "warm lead", "Cold Lead", "qualified", "appointment", "under contract", "closed"):
        assert roi.is_qualified(s), s
    for s in ("", "lead", "new lead", "Not Qualified", "unqualified", "disqualified", "dead"):
        assert not roi.is_qualified(s), s
    roll = roi.rollup([{"channel": "meta", "stage": "Hot Lead"}, {"channel": "meta", "stage": "new lead"},
                       {"channel": "meta", "stage": "appointment"}], {"meta": 300.0})
    m = roll["channels"]["meta"]
    assert m["qualified"] == 2 and m["cost_per_qualified"] == 150.0 and m["qualified_rate"] == 66.7
    assert m["lead_to_appointment"] == 33.3


def test_cohorts_read_a_month_at_120_days():
    from inbound import roi
    spend = {"2026-07": {"google_ads": 2000.0, "meta": 1000.0}, "2026-11": {"google_ads": 500.0}}
    rows = roi.cohorts(_leads(), spend, NOW)
    jul, nov = rows[0], rows[-1]
    assert jul["month"] == "2026-07" and jul["ready"] and jul["leads"] == 4 and jul["contract"] == 2 and jul["closed"] == 1
    assert jul["spend"] == 3000.0 and jul["cost_per_contract"] == 1500.0 and jul["cost_per_deal"] == 3000.0
    assert jul["revenue"] == 15000.0 and jul["qualified"] == 3
    assert not nov["ready"] and nov["cost_per_contract"] is None and nov["ready_on"] == "2027-03-30"
    assert roi.newest_ready(rows)["month"] == "2026-07"
    g = roi.cohorts(_leads(), spend, NOW, channel="google_ads")[0]
    assert g["leads"] == 2 and g["spend"] == 2000.0 and g["cost_per_contract"] == 1000.0
    one = roi.cohorts(_leads(), {"2026-07": 3000.0}, NOW, channel="meta")[0]
    assert one["spend"] == 0.0 and one["cost_per_contract"] is None
    assert roi.cohorts(_leads(), spend, date(2026, 11, 28))[0]["ready"]
    assert not roi.cohorts(_leads(), spend, date(2026, 11, 27))[0]["ready"]


def test_cohort_line_in_words():
    from inbound import roi
    rows = roi.cohorts(_leads(), {"2026-07": 3000.0, "2026-11": 500.0}, NOW)
    assert roi.cohort_line(rows[0]) == ("July 2026 leads, read at 120 days: $3,000 spent, 4 leads, 2 contracts and 1 deal: "
                                        "$1,500 a contract, $3,000 a deal")
    assert roi.cohort_line(rows[0], normal={"contract": "$3,500 or less"}).endswith(
        "$1,500 a contract (normal $3,500 or less), $3,000 a deal")
    assert roi.cohort_line(rows[-1]) == "November 2026 leads: not read until 2027-03-30 (its leads are still in play)"
    signed = roi.cohorts([{"received_at": "2026-07-03", "stage": "under_contract"},
                          {"received_at": "2026-07-04", "stage": "under_contract"}], {"2026-07": 2000.0}, NOW)[0]
    assert roi.cohort_line(signed).endswith("2 leads, 2 contracts, no closed deal yet: $1,000 a contract")
    dry = roi.cohorts([{"received_at": "2026-07-03", "stage": "new lead"}, {"received_at": "2026-07-04", "stage": "lead"}],
                      {"2026-07": 900.0}, NOW)[0]
    assert roi.cohort_line(dry) == "July 2026 leads, read at 120 days: $900 spent on 2 leads, and no contract came of them"
    free = roi.cohorts([{"received_at": "2026-07-03", "stage": "closed"}], {}, NOW)[0]
    assert roi.cohort_line(free).endswith("no ad spend recorded for the month") and roi.cohort_line({}) == ""


def test_close_rates_and_months():
    from inbound import roi
    rows = roi.cohorts(_leads(), {}, NOW)
    assert roi.close_rates(rows) == {"qualified": None, "appointment": None, "offer": None, "contract": None}
    leads = [{"stage": "closed"}] * 2 + [{"stage": "Hot Lead"}] * 8
    assert roi.close_rates(leads)["qualified"] == 0.2
    assert roi.month_of("2026-07-12T10:00:00Z") == "2026-07" and roi.month_of(date(2026, 1, 5)) == "2026-01"
    assert roi.month_of("") == "" and roi.month_of("2026-13-01") == "" and roi.month_name("2026-07") == "July 2026"
    assert roi.month_end("2028-02") == date(2028, 2, 29)


# ---------------------------------------------------------------------- the scoreboard's new lines
def _seed(crm_recs, n, when, channel, avatar=None, junk=None, flags=(), status="new lead"):
    from agents.selftest_inbound_nova import _rec
    from inbound import history
    u = "r-%d" % n
    crm_recs.append(_rec(u, "%d Example St" % n, "37917", "o-%d" % n, "Pat", "Sample", status=status))
    body = {"key": "p:86555501%02d" % n, "received_at": when.strftime("%Y-%m-%dT%H:%M:%SZ"), "source_form": "website",
            "first_name": "Pat", "street": "%d Example St" % n}
    if avatar:
        body["avatar"] = avatar
    if junk is not None:
        body["quality"] = {"junk": junk, "flags": list(flags), "checked_at": "2026-12-05T12:00:00Z"}
    history.add_lead(body, channel, "test", "written", u)


def test_report_shows_normal_avatars_quality_and_the_cohort(box, no_avatars):
    from agents.autopilot import inbound_nova as nova
    from agents.selftest_inbound_nova import PROFILE, FakeCRM
    from inbound import history
    recs, n = [], 0
    week = NOW - timedelta(days=2)
    for avatar, status in (("inherited", "Hot Lead"), ("inherited", "new lead"), ("repairs", "Warm Lead"),
                           ("general", "new lead"), ("landlord", "underwrite")):
        n += 1
        _seed(recs, n, week, "google_ads", avatar, junk=False, status=status)
    for avatar, junk, flags in (("inherited", True, ["out_of_area"]), ("vacant", True, ["duplicate"]), ("repairs", False, [])):
        n += 1
        _seed(recs, n, week, "meta", avatar, junk=junk, flags=flags, status="Cold Lead" if not junk else "new lead")
    july = datetime(2026, 7, 12, 15, 0, tzinfo=timezone.utc)
    for status in ("under_contract", "Hot Lead", "new lead", "under_contract"):
        n += 1
        _seed(recs, n, july, "google_ads", status=status)
    for d in range(1, 32):
        history.snapshot("google_ads", "2026-07-%02d" % d, {"spend": 70.0})
    history.snapshot("google_ads", "2026-12-05", {"spend": 600.0, "campaigns": [
        {"name": "Sellers | Search", "spend": 380.0}, {"name": "situation_inherited", "spend": 220.0}]})
    history.snapshot("meta", "2026-12-05", {"spend": 240.0, "adsets": [
        {"name": "AS01 Inherited house | as_is", "spend": 150.0}, {"name": "AS02 Needs work | as_is", "spend": 90.0}]})
    rep = nova.build_report(7, now=NOW, crm=FakeCRM(recs), pol=None, profile=PROFILE)
    text = "\n".join(rep["lines"])
    assert rep["stages_read"] and rep["market"] == "mid"
    assert "Google Ads $600 spent, 5 leads, $120 a lead (normal $150 to $280)" in text
    assert "$80 a lead (normal $40 to $100)" in text
    assert ("Against normal (industry figures, directional): Google Ads 60% qualified (normal 40% or more), 20% to an "
            "appointment (normal 25% to 35%).") in text
    assert "Facebook and Instagram ads 33% qualified" not in text          # 3 Meta leads: its rates wait for 5
    meta_q = next(x for x in rep["normal"] if x["channel"] == "meta" and x["label"] == "qualified")
    assert meta_q["value"] == 33.3 and meta_q["verdict"] == ""             # kept for the file, never judged
    assert ("Too few to judge yet (a channel is judged at 20 leads or 2 contracts): Google Ads with 5 leads, Facebook "
            "and Instagram ads with 3 leads.") in text
    assert ("By avatar: Inherited house 3 (1 qualified, $370 a qualified lead); Needs work 2 (2 qualified, $45 a "
            "qualified lead)") in text and "Empty house 1 (none qualified, spend not tied)" in text
    assert rep["lines"][0].endswith("; junk 2 of 8 checked (25%, normal 15% or less): out of the area 1, duplicate 1.")
    assert len(rep["lines"]) <= 12
    assert ("Cohort, July 2026 leads, read at 120 days: $2,170 spent, 4 leads, 2 contracts, no closed deal yet: "
            "$1,085 a contract (normal $3,500 or less).") in text
    assert rep["avatar_spend"] == {"inherited": 370.0, "repairs": 90.0} and rep["quality"]["share"] == 25.0
    md = nova.report_markdown(rep, "Inbound scoreboard")
    assert "| Inherited house | 3 | 1 | $370 | $370 |" in md and "| Google Ads | cost per lead | $120 | $150 to $280 |" in md
    assert "replace with your own after 20 leads" in md
    assert "## Lead quality" in md and "Lead quality: 2 of 8 leads checked were junk (25%, normal 15% or less)" in md


def test_report_says_once_when_no_spend_is_tied(box, no_avatars):
    from agents.autopilot import inbound_nova as nova
    from agents.selftest_inbound_nova import PROFILE, FakeCRM
    from inbound import history
    recs = []
    for i, avatar in enumerate(("inherited", "repairs"), 1):
        _seed(recs, i, NOW - timedelta(days=1), "meta", avatar, status="Warm Lead")
    history.snapshot("meta", "2026-12-06", {"spend": 200.0})
    rep = nova.build_report(7, now=NOW, crm=FakeCRM(recs), pol=None, profile=PROFILE, with_cohort=False)
    line = next(x for x in rep["lines"] if x.startswith("By avatar:"))
    assert line == ("By avatar: Inherited house 1 (1 qualified); Needs work 1 (1 qualified); spend not tied to an "
                    "avatar yet (no ad set or ad group name carries one).")
    assert not any(x.startswith("Lead quality") for x in rep["lines"]) and rep["cohort"] == {}
    blind = nova.build_report(7, now=NOW, crm=None, pol=None, profile=PROFILE, with_cohort=False)
    assert not blind["stages_read"] and not any("qualified (normal" in x for x in blind["lines"])


def test_avatar_line_waits_for_a_real_avatar(no_avatars):
    from agents.autopilot import inbound_nova as nova
    general = [{"avatar": "general", "name": "General", "leads": 6, "qualified": 2, "spend": None, "cost_per_qualified": None}]
    assert nova.avatar_line(general, True) == "" and nova.avatar_line([], True) == ""
    mixed = general + [{"avatar": "listed", "name": "Didn't sell", "leads": 1, "qualified": 0, "spend": 120.0,
                        "cost_per_qualified": None}]
    assert nova.avatar_line(mixed, True) == ("By avatar: General 6 (2 qualified, spend not tied); Didn't sell 1 "
                                             "(none qualified, $120 spent).")
    assert nova.avatar_line(mixed, False) == "By avatar: General 6 (spend not tied); Didn't sell 1 ($120 spent)."


def test_quality_clause_and_rate_floor():
    from agents.autopilot import inbound_nova as nova
    assert nova.quality_clause({"checked": 0}) == ""
    q = {"checked": 10, "junk": 0, "unchecked": 2, "flags": [], "share": 0.0}
    assert nova.quality_clause(q) == "junk 0 of 10 checked (0%, normal 15% or less); 2 not checked"
    rows = [{"channel": "meta", "label": "qualified", "value": 50.0, "unit": "pct", "normal": "20% or more",
             "verdict": "", "leads": 4, "contracts": 0},
            {"channel": "meta", "label": "cost per contract", "value": 900.0, "unit": "usd", "normal": "$1,000 to $5,000",
             "verdict": "", "leads": 4, "contracts": 1}]
    assert nova.normal_line(rows) == ("Against normal (industry figures, directional): Facebook and Instagram ads $900 a "
                                      "contract (normal $1,000 to $5,000).")
    assert nova.normal_line(rows[:1]) == ""
    rows[0]["leads"] = nova.RATES_FROM
    assert "50% qualified (normal 20% or more)" in nova.normal_line(rows)


def test_speed_line_carries_the_normal():
    from agents.autopilot import inbound_nova as nova
    line = nova.speed_line({"called": 3, "never": 1, "on_call": 0, "median": 12.0, "slowest": 95.0})
    assert line.startswith("Speed to lead: median 12 minutes to the first call (normal 5 minutes or less)")


def test_report_block_accepts_the_cohort_settings():
    from agents.autopilot import inbound_nova, policy
    ok = policy.Stage("r", "inboundreport", "inbound", "plan", "", [], [], {"cohort": False, "cohort_reads": 80})
    assert inbound_nova.block_problems(ok) == []
    bad = policy.Stage("r", "inboundreport", "inbound", "plan", "", [], [], {"cohort": "yes", "cohort_reads": 900})
    probs = inbound_nova.block_problems(bad)
    assert any("cohort" in p and "true or false" in p for p in probs) and any("cohort_reads" in p for p in probs)


# ---------------------------------------------------------------------- the doctor's new lines
def test_doctor_conversion_and_audience_lines(box, monkeypatch):
    from agents import store
    from agents.workflows import inbound_doctor
    from inbound import history
    lines = inbound_doctor.conversion_lines(None)
    assert "datamanager scope" in lines[0] and "deploy/inbound_google_connect.py" in lines[0] and "2026-12-07" in lines[0]
    assert any("has sent no test yet" in x for x in lines) and not any("refusal" in x for x in lines)
    history.kv_set(inbound_doctor.DM_ERROR_KEY, json.dumps({"error": "PERMISSION_DENIED: the API is not enabled",
                                                            "at": "2026-12-06T10:00:00Z"}))
    store.kv_set(inbound_doctor.WEBHOOK_TEST_KEY, "2026-12-06T11:00:00Z")
    lines = inbound_doctor.conversion_lines(None)
    assert "The last Data Manager refusal: PERMISSION_DENIED: the API is not enabled (2026-12-06T10:00:00Z)" in lines
    assert any("its test delivery arrived 2026-12-06T11:00:00Z" in x for x in lines)
    monkeypatch.setenv("INBOUND_GOOGLE_UPLOAD", "ads_api")
    assert "allowlisted" in inbound_doctor.conversion_lines(None)[0]
    aud = " ".join(inbound_doctor.audience_lines())
    assert "is_eligible_for_sac_campaigns" in aud and "lookalikes do not exist" in aud and "first-party" in aud


def test_doctor_shows_the_setup_steps_when_no_test_arrived(box, monkeypatch):
    from agents.workflows import inbound_doctor
    monkeypatch.setattr(inbound_doctor, "_setup_steps", lambda: ["Open Sequence Builder", "Add a webhook action."])
    text = next(x for x in inbound_doctor.conversion_lines(None) if "sent no test yet" in x)
    assert text.endswith("to add it: 1) Open Sequence Builder; 2) Add a webhook action")


def test_doctor_steps_never_carry_the_hook_secret(box, monkeypatch):
    from agents import config
    from agents.workflows import inbound_doctor
    acn = pytest.importorskip("agents.workflows.ad_conversion_now")
    monkeypatch.setattr(config, "WEBHOOK_SECRET", "hook-secret-0123456789")
    monkeypatch.setattr(config, "PUBLIC_URL", "https://brain.example.com")
    assert not any("hook-secret-0123456789" in s for s in inbound_doctor._setup_steps())
    monkeypatch.setattr(acn, "conversion_setup_steps", lambda url, secret: [
        "Add a webhook at %s/hooks/datasift/%s/inbound-conversion" % (url, config.WEBHOOK_SECRET)])
    assert inbound_doctor._setup_steps() == [
        "Add a webhook at https://brain.example.com/hooks/datasift/<AGENTS_WEBHOOK_SECRET>/inbound-conversion"]
    line = next(x for x in inbound_doctor.conversion_lines(None) if "sent no test yet" in x)
    assert "stands in for the hook's secret" in line and "hook-secret-0123456789" not in line


# ---------------------------------------------------------------------- the files
MINE = ("src/inbound/benchmarks.py", "src/inbound/roi.py", "src/agents/workflows/budget_plan.py",
        "src/agents/workflows/channel_roi.py", "src/agents/workflows/inbound_report.py",
        "src/agents/workflows/inbound_doctor.py", "src/agents/autopilot/inbound_nova.py",
        "src/agents/selftest_inbound_nova.py", "tests/test_inbound_benchmarks.py")
# Short hashes of names and sources shipped text never carries (the words themselves stay out of this file).
NEVER = {"01445f201522cb54", "22ea9c10860d09a0", "23635671b14ff3f6", "24748760b09941e7", "3f05dae386566fdf",
         "58c373b451d89ca0", "6964dc14d0dd59af", "70237ea0da277664", "80e8e380eab7357a", "994b13a056ee0664",
         "b96482290a873ee9", "d9cae50b386b9483", "df26d7668cb4bb79", "e83cdfbca52077fa", "ea5bdc79db438b57",
         "f681a08401e7bc9a", "fd2ae7d26765e525"}


def test_files_hold_no_dash_backspace_crlf_or_source_name():
    for f in MINE:
        raw = (ROOT / f).read_bytes()
        text = raw.decode("utf-8")
        assert chr(0x2014) not in text and chr(0x2013) not in text, f
        assert b"\x08" not in raw and b"\r\n" not in raw, f
        words = re.findall(r"[a-z]+", text.lower())
        grams = set(words) | {" ".join(words[i:i + 2]) for i in range(len(words) - 1)}
        hits = {hashlib.sha256(g.encode()).hexdigest()[:16] for g in grams} & NEVER
        assert not hits, f
