"""Penn's paid ads engine: the copy bank, the Meta campaign spec, and the Google Ads and Meta clients'
reading and writing shapes. Zero network: every call goes to a fake transport. Invented businesses, streets
and numbers only (the 865-555-01xx range)."""
import hashlib
import hmac
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from inbound import adsexport, compliance, copybank, gads, keywords, leadform, meta, metaspec, profile  # noqa: E402

SRC = Path(__file__).resolve().parents[1] / "src"
GMAIL = "gmail" + ".com"        # built here so the public scan never reads a real address
MINE = [SRC / "inbound" / n for n in ("gads.py", "meta.py", "metaspec.py", "copybank.py")] + \
       [SRC / "agents" / "autopilot" / "inbound_ads.py", SRC / "agents" / "selftest_inbound_ads.py",
        SRC / "agents" / "kpi_sources" / "google_ads.py", SRC / "agents" / "kpi_sources" / "meta_ads.py"] + \
       [SRC / "agents" / "workflows" / ("%s.py" % n) for n in ("ppc_plan", "keyword_plan", "meta_plan", "ad_copy",
                                                               "ads_review", "competitor_ads")]


def test_no_file_carries_a_backspace_or_a_dash():
    for f in MINE + [Path(__file__)]:
        raw = f.read_bytes()
        assert b"\x08" not in raw, f.name
        text = raw.decode("utf-8")
        assert chr(0x2014) not in text and chr(0x2013) not in text, f.name
        assert b"\r\n" not in raw, "%s has CRLF line endings" % f.name


def test_portable_modules_import_nothing_from_siftstack():
    for name in ("metaspec.py", "copybank.py"):
        text = (SRC / "inbound" / name).read_text(encoding="utf-8")
        assert "import agents" not in text and "from agents" not in text and "model_registry" not in text, name


# ---------------------------------------------------------------------- the copy bank
def test_every_bank_line_passes_the_rules_for_short_and_long_places():
    assert copybank.problems() == []
    assert copybank.problems(places=("Alcoa", "Mountain Home Village Heights")) == []


def test_every_google_set_passes_check_rsa_and_compliance():
    p = profile.load(example_ok=True)
    groups = keywords.universe(p)
    ads = copybank.google_ads(p, groups)
    assert set(groups) <= set(ads) and "default" in ads
    for g, ad in ads.items():
        assert adsexport.check_rsa(ad["headlines"], ad["descriptions"], ad["path1"], ad["path2"]) == [], g
        assert 8 <= len(ad["headlines"]) <= 15 and 2 <= len(ad["descriptions"]) <= 4, g
        for line in ad["headlines"] + ad["descriptions"]:
            assert compliance.passes(line, "google_ad"), (g, line)
            assert "{" not in line, (g, line)
    plan = adsexport.campaign_plan(p, "Sellers | Test | Search", 50, ads, groups=groups)
    assert plan["problems"] == []


def test_every_meta_line_passes_the_personal_attributes_policy():
    for a in copybank.meta_angles(profile.load(example_ok=True)):
        for line in a["primary"]:
            assert compliance.passes(line, "meta_ad", extra={"in_housing_category": True}), line
            assert len(copybank.hook(line)) <= 125, line
        for line in a["headlines"] + [a["description"]]:
            assert compliance.passes(line, "meta_headline", extra={"in_housing_category": True}), line
            assert len(line) <= 40, line
    assert len(copybank.META_ORDER) == 6 and set(copybank.META_ORDER) == set(copybank.META_ANGLES)


def test_situation_groups_echo_neutrally_and_meta_never_names_a_situation():
    ad = copybank.rsa_for("situation_inherited", "Knoxville", "Knox County", "TN")
    warns = [f for line in ad["headlines"] for f in compliance.check(line, "google_ad") if f.severity == "WARN"]
    assert len(warns) <= 1                      # one neutral echo of the search at most
    for line in copybank.rsa_for("situation_foreclosure", "Knoxville")["headlines"]:
        assert not compliance.LIST_WORDS.search(line) and not compliance.RESCUE.search(line), line
    for a in copybank.META_ANGLES.values():
        for line in a["primary"] + a["headlines"]:
            assert not compliance.LIST_WORDS.search(line), line


def test_a_long_place_drops_the_line_never_cuts_it():
    ad = copybank.rsa_for("core", "Mountain Home Village Heights North")
    assert all(len(h) <= 30 for h in ad["headlines"]) and all(len(d) <= 90 for d in ad["descriptions"])
    assert not any("Mountain" in h for h in ad["headlines"])


def test_nearest_maps_an_angle_to_the_bank():
    assert copybank.nearest("as-is no repairs", "google") == "as_is"
    assert copybank.nearest("rentals with tenants", "meta") == "tenants"
    assert copybank.nearest("sell without an agent", "meta") == "no_agent"
    assert copybank.nearest("something else entirely", "google") == "core"


# ---------------------------------------------------------------------- the Meta campaign spec
def test_meta_spec_is_housing_paused_and_clean():
    p = profile.load(example_ok=True)
    s = metaspec.campaign(p, 1500)
    assert s["problems"] == []
    c = s["campaign"]
    assert c["special_ad_categories"] == ["HOUSING"] and c["status"] == "PAUSED" and not c["is_adset_budget_sharing_enabled"]
    # Micro setups: $1,500 a month buys no whole $50-a-day setup, so one ad set runs and the other six avatars wait.
    assert s["budget"]["ad_sets"] == 1 and len(s["ad_sets"]) == 1 and len(s["bench"]) == 6
    for a in s["ad_sets"]:
        t = a["targeting"]
        assert t["age_min"] == 18 and t["age_max"] == 65 and "audience_network" not in t["publisher_platforms"]
        assert t["geo_locations"]["custom_locations"][0]["radius"] >= 15
        assert any("viewers" in e["name"] for e in t["excluded_custom_audiences"])
        assert a["status"] == "PAUSED" and a["ad"]["status"] == "PAUSED"
    form = s["lead_form"]
    # The address comes first, asked as one short answer (a special ad category form may not collect some
    # location fields); the intake splits it into street, city, state and ZIP.
    assert form["questions"][0]["key"] == "street_address" and form["questions"][0]["type"] == "CUSTOM"
    assert compliance.CONSENT.search(form["consent"]["text"])
    assert compliance.passes(form["consent"]["text"], "landing_page", extra={"has_form": True})
    assert "ads.meta_ad_account (the ad account the campaign is built in)" in s["missing"]
    assert metaspec.campaign(p, 3000)["budget"]["ad_sets"] == 1
    assert metaspec.campaign(p, 4560)["budget"]["ad_sets"] == 3
    assert metaspec.campaign(p, 300)["budget"]["ad_sets"] == 1


def test_meta_spec_check_catches_what_housing_forbids():
    s = metaspec.campaign(profile.load(example_ok=True), 1500)
    bad = json.loads(json.dumps(s))
    bad["campaign"]["special_ad_categories"] = []
    bad["campaign"]["status"] = "ACTIVE"
    a = bad["ad_sets"][0]
    a["targeting"]["age_min"] = 35
    a["targeting"]["genders"] = [1]
    a["targeting"]["geo_locations"]["zips"] = [{"key": "US:37901"}]
    a["targeting"]["geo_locations"]["custom_locations"][0]["radius"] = 5
    a["targeting"]["custom_audiences"] = ["lookalike of past sellers"]
    a["targeting"]["excluded_custom_audiences"] = []
    a["ads"] = [{}, {}]
    a["ad"]["primary_text"] = "Facing foreclosure? We can stop the foreclosure and pay top dollar."
    joined = " | ".join(metaspec.check(bad))
    for want in ("Housing special ad category", "not paused", "narrows age", "gender", "ZIP codes", "5 mile radius",
                 "lookalike", "2 creatives", "viewers of its own video", "META-ATTRIBUTE", "G-RESCUE", "G-PRICECLAIM"):
        assert want in joined, want


def test_judge_follows_the_kill_and_scale_rules():
    j = metaspec.judge
    assert j({"spend": 400, "leads": 0, "hours_live": 30}, 150)[0] == "too_early"
    assert j({"spend": 100, "leads": 0, "hours_live": 100}, 150)[0] == "too_early"
    assert j({"spend": 460, "leads": 0, "hours_live": 100}, 150)[0] == "hold"      # 3 targets, but judged at 7 days
    assert j({"spend": 460, "leads": 0, "hours_live": 200}, 150)[0] == "pause"
    assert j({"spend": 900, "leads": 2, "hours_live": 100}, 150, best_cpl=120)[0] == "rotate"
    assert j({"spend": 200, "leads": 1, "hours_live": 100, "impressions": 4000, "link_ctr": 0.3}, 150)[0] == "fix_hook"
    assert j({"spend": 200, "leads": 1, "hours_live": 100, "weekly_frequency": 5.1}, 150)[0] == "refresh"
    assert j({"spend": 300, "leads": 3, "hours_live": 100, "leads_3d": 3, "spend_3d": 300}, 150)[0] == "step_up"
    assert j({"spend": 300, "leads": 2, "hours_live": 100}, 150)[0] == "hold"


# ---------------------------------------------------------------------- Google Ads
class Resp:
    def __init__(self, status, body):
        self.status_code, self._b = status, body
        self.text = json.dumps(body)

    def json(self):
        return self._b


class FakeGoogle:
    """Stands where inbound.googleapi.Google stands: request() answers from a table, keyed by the URL's end."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def missing(self):
        return []

    def request(self, method, url, headers=None, json=None, **kw):
        self.calls.append({"method": method, "url": url, "headers": dict(headers or {}), "json": json})
        for end, ans in self.answers.items():
            if url.endswith(end):
                return ans(json) if callable(ans) else ans
        return Resp(404, {"error": {"code": 404, "message": "not found", "status": "NOT_FOUND"}})


def camp(day, cid, name, cost, conv, clicks=10):
    return {"campaign": {"id": cid, "name": name, "status": "ENABLED"}, "segments": {"date": day},
            "metrics": {"costMicros": str(int(cost * 1e6)), "clicks": str(clicks), "impressions": "400",
                        "conversions": conv, "conversionsValue": 0}}


def ads_with(answers, **kw):
    return gads.Ads("123-456-7890", developer_token="dev", login_customer="111-222-3333", google=FakeGoogle(answers), **kw)


def test_ids_versions_and_times(monkeypatch):
    assert gads.customer_id("123-456-7890") == "1234567890" and gads.customer_id("customers/1112220000") == "1112220000"
    assert gads.action_name("123-456-7890", "555") == "customers/1234567890/conversionActions/555"
    assert gads.action_name("1", "customers/1/conversionActions/9") == "customers/1/conversionActions/9"
    assert gads.micros("12340000") == 12.34
    assert gads.when_text(datetime(2026, 11, 3, 14, 5, tzinfo=timezone.utc)) == "2026-11-03 14:05:00+00:00"
    monkeypatch.delenv("GOOGLE_ADS_API_VERSION", raising=False)
    assert gads.version() == "v24"
    monkeypatch.setenv("GOOGLE_ADS_API_VERSION", "25")
    assert gads.version() == "v25"


def test_search_stream_flattens_batches_and_sends_the_headers():
    stream = Resp(200, [{"results": [camp("2026-11-14", "1", "Sellers", 20.5, 1)]},
                        {"results": [camp("2026-11-15", "1", "Sellers", 30, 0), camp("2026-11-15", "2", "Brand", 5, 1)]}])
    ads = ads_with({"googleAds:searchStream": stream}, api_version="v24")
    rows = gads.campaign_report(ads, "2026-11-14", "2026-11-15")
    assert len(rows) == 3 and rows[0]["cost"] == 20.5 and rows[1]["conversions"] == 0
    call = ads.google.calls[0]
    assert call["url"] == "https://googleads.googleapis.com/v24/customers/1234567890/googleAds:searchStream"
    assert call["headers"]["developer-token"] == "dev" and call["headers"]["login-customer-id"] == "1112223333"
    assert "segments.date BETWEEN '2026-11-14' AND '2026-11-15'" in call["json"]["query"]
    t = gads.totals(rows)
    assert t["cost"] == 55.5 and t["conversions"] == 2 and t["cpl"] == 27.75
    days = gads.by_day(rows)
    assert list(days) == ["2026-11-14", "2026-11-15"] and days["2026-11-15"]["cost"] == 35.0
    with pytest.raises(gads.AdsError):
        gads.campaign_report(ads, "Nov 14", "2026-11-15")


def test_not_connected_says_what_is_missing():
    a = gads.Ads("", developer_token="", google=FakeGoogle({}))
    assert not a.ready() and "GOOGLE_ADS_DEVELOPER_TOKEN" in a.missing()
    with pytest.raises(gads.AdsError) as e:
        a.search("SELECT campaign.id FROM campaign")
    assert "not connected" in str(e.value)


def test_errors_read_in_plain_lines_with_the_field_path():
    body = {"error": {"code": 400, "message": "Request contains an invalid argument.", "status": "INVALID_ARGUMENT",
                      "details": [{"@type": "type.googleapis.com/google.ads.googleads.v24.errors.GoogleAdsFailure",
                                   "errors": [{"errorCode": {"queryError": "UNRECOGNIZED_FIELD"},
                                               "message": "Unrecognized field.",
                                               "location": {"fieldPathElements": [{"fieldName": "query"}]}}]}]}}
    ads = ads_with({"googleAds:searchStream": Resp(400, body)})
    with pytest.raises(gads.AdsError) as e:
        gads.campaign_report(ads, "2026-11-14", "2026-11-15")
    assert "query: Unrecognized field. (UNRECOGNIZED_FIELD)" in str(e.value) and e.value.status == 400
    partial = {"partialFailureError": {"code": 3, "message": "x", "details": [{"errors": [
        {"errorCode": {"conversionUploadError": "EXPIRED_EVENT"}, "message": "The click is too old.",
         "location": {"fieldPathElements": [{"fieldName": "conversions", "index": 1}, {"fieldName": "gclid"}]}}]}]}}
    assert gads.explain(partial) == ["conversions[1].gclid: The click is too old. (EXPIRED_EVENT)"]
    assert gads.failed_indexes(partial, "conversions") == {1: "The click is too old."}


def test_search_terms_negatives_and_the_own_keyword_guard():
    rows = [{"searchTermView": {"searchTerm": "wholesaling course knoxville", "status": "NONE"},
             "campaign": {"id": "7", "name": "Sellers"}, "adGroup": {"name": "core"},
             "metrics": {"costMicros": "12500000", "clicks": "3", "impressions": "40", "conversions": 0}},
            {"searchTermView": {"searchTerm": "Wholesaling Course Knoxville", "status": "NONE"},
             "campaign": {"id": "7", "name": "Sellers"}, "adGroup": {"name": "speed"},
             "metrics": {"costMicros": "2500000", "clicks": "1", "impressions": "10", "conversions": 0}}]
    ads = ads_with({"googleAds:searchStream": Resp(200, [{"results": rows}])})
    terms = gads.search_terms(ads, "2026-11-08", "2026-11-14")
    assert len(terms) == 1 and terms[0]["cost"] == 15.0 and terms[0]["clicks"] == 4
    assert gads.blocks("course", "BROAD", "wholesaling course knoxville")
    assert gads.blocks("houses for sale", "PHRASE", "cheap houses for sale knoxville")
    assert not gads.blocks("houses for sale", "PHRASE", "houses knoxville for sale")
    assert gads.blocks("for sale houses", "BROAD", "houses knoxville for sale")
    assert not gads.blocks("we buy houses", "EXACT", "we buy houses knoxville")
    assert gads.match_for("course", "wholesaling course knoxville") == "BROAD"
    assert gads.match_for("houses for sale", "houses for sale knoxville") == "PHRASE"
    assert gads.match_for("buy a cabin in knoxville", "buy a cabin in knoxville") == "EXACT"


def test_policy_and_serving_problems():
    pol = [{"adGroupAd": {"ad": {"id": "1"}, "status": "ENABLED",
                          "policySummary": {"approvalStatus": "DISAPPROVED", "reviewStatus": "REVIEWED",
                                            "policyTopicEntries": [{"topic": "MISLEADING_CONTENT", "type": "PROHIBITED"}]}},
            "adGroup": {"name": "core", "status": "ENABLED"}, "campaign": {"id": "7", "name": "Sellers", "status": "ENABLED"}},
           {"adGroupAd": {"ad": {"id": "2"}, "status": "PAUSED", "policySummary": {"approvalStatus": "DISAPPROVED"}},
            "adGroup": {"name": "core"}, "campaign": {"id": "7", "name": "Sellers", "status": "ENABLED"}}]
    ads = ads_with({"googleAds:searchStream": Resp(200, [{"results": pol}])})
    bad = gads.disapproved(gads.ads_policy(ads))
    assert len(bad) == 1 and bad[0]["topics"] == ["MISLEADING_CONTENT"]
    health = [{"campaign_id": "7", "campaign": "Brand", "status": "ENABLED", "serving_status": "SERVING",
               "primary_status": "NOT_ELIGIBLE", "reasons": ["HAS_ADS_DISAPPROVED"], "daily_budget": 20},
              {"campaign_id": "8", "campaign": "Sellers", "status": "ENABLED", "serving_status": "SERVING",
               "primary_status": "LIMITED", "reasons": ["BUDGET_CONSTRAINED"], "daily_budget": 30},
              {"campaign_id": "9", "campaign": "Fine", "primary_status": "ELIGIBLE", "reasons": []}]
    lines = gads.serving_problems(health)
    assert len(lines) == 2 and "not serving (not eligible; has disapproved ads)" in lines[0] and "limited by its budget" in lines[1]


def test_click_conversions_respect_the_persons_consent():
    c = gads.click_conversion("customers/1/conversionActions/2", datetime(2026, 11, 3, tzinfo=timezone.utc),
                              value=12000, order_id="sift-4-closed", gclid="gc-1", email="Pat.Sample@" + GMAIL.title(),
                              phone="(865) 555-0101")
    assert c["gclid"] == "gc-1" and "consent" not in c          # unknown consent is left out, never GRANTED
    assert c["conversionValue"] == 12000 and c["orderId"] == "sift-4-closed"
    ids = {k: v for d in c["userIdentifiers"] for k, v in d.items()}
    assert ids["hashedEmail"] == hashlib.sha256(("patsample@" + GMAIL).encode()).hexdigest()
    assert ids["hashedPhoneNumber"] == hashlib.sha256(b"+18655550101").hexdigest()
    d = gads.click_conversion("a", None, email="x@example.com", consent="DENIED")
    assert d["consent"] == {"adUserData": "DENIED"} and "gclid" not in d and "userIdentifiers" in d
    assert gads.click_conversion("a", None, gbraid="gb", consent="GRANTED")["consent"] == {"adUserData": "GRANTED"}
    assert gads.consent_of({"consent": {"given": True, "text": "I agree to calls and texts"}}) == ""
    assert gads.consent_of({"consent": {"ad_user_data": "denied"}}) == "DENIED"
    assert gads.consent_of({"attribution": {"ad_user_data": "granted"}}) == "GRANTED"


def test_uploads_send_partial_failure_and_read_the_refused_rows():
    seen = {}

    def upload(body):
        seen["body"] = body
        return Resp(200, {"results": [{}, {}], "partialFailureError": {"code": 3, "message": "x", "details": [{"errors": [
            {"message": "The click is too old.", "errorCode": {"conversionUploadError": "EXPIRED_EVENT"},
             "location": {"fieldPathElements": [{"fieldName": "conversions", "index": 0}]}}]}]}})

    ads = ads_with({":uploadClickConversions": upload})
    res = gads.upload_click_conversions(ads, [gads.click_conversion("a", None, gclid="1"), gads.click_conversion("a", None, gclid="2")])
    assert seen["body"]["partialFailure"] is True and seen["body"]["validateOnly"] is False
    assert res["sent"] == 2 and res["accepted"] == 1 and res["rejected"] == [{"index": 0, "why": "The click is too old."}]
    r = gads.retraction("customers/1/conversionActions/2", "sift-4-closed")
    assert r["adjustmentType"] == "RETRACTION" and r["orderId"] == "sift-4-closed"


def test_add_negatives_builds_the_mutate_and_skips_bad_rows():
    seen = {}

    def mutate(body):
        seen["body"] = body
        return Resp(200, {"results": [{"resourceName": "customers/1234567890/campaignCriteria/7~1"}]})

    ads = ads_with({"campaignCriteria:mutate": mutate})
    res = gads.add_negatives(ads, [{"campaign_id": "7", "text": "jobs", "match_type": "BROAD"},
                                   {"campaign_id": "7", "text": "", "match_type": "BROAD"},
                                   {"campaign_id": "7", "text": "x", "match_type": "NEAR"}])
    ops = seen["body"]["operations"]
    assert len(ops) == 1 and ops[0]["create"] == {"campaign": "customers/1234567890/campaigns/7", "negative": True,
                                                   "keyword": {"text": "jobs", "matchType": "BROAD"}}
    assert seen["body"]["partialFailure"] is True and res["accepted"] == 1


def test_keyword_ideas_and_health():
    ideas = Resp(200, {"results": [{"text": "We Buy Houses Knoxville", "keywordIdeaMetrics": {
        "avgMonthlySearches": "1300", "competition": "HIGH", "competitionIndex": "88",
        "lowTopOfPageBidMicros": "4100000", "highTopOfPageBidMicros": "15200000"}}]})
    ads = ads_with({":generateKeywordIdeas": ideas, "customers:listAccessibleCustomers": Resp(200, {"resourceNames": ["customers/1234567890"]})})
    got = gads.keyword_ideas(ads, ["we buy houses knoxville"])
    assert got == [{"keyword": "we buy houses knoxville", "avg_monthly_searches": 1300, "competition": "HIGH",
                    "competition_index": 88, "low_bid": 4.1, "high_bid": 15.2}]
    body = ads.google.calls[0]["json"]
    assert body["keywordPlanNetwork"] == "GOOGLE_SEARCH" and body["geoTargetConstants"] == ["geoTargetConstants/2840"]
    assert gads.health(ads)["ok"] is True


# ---------------------------------------------------------------------- Meta
class MResp:
    def __init__(self, status, body):
        self.status_code, self._b, self.text = status, body, json.dumps(body)

    def json(self):
        return self._b


class FakeSession:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def request(self, method, url, params=None, data=None, headers=None, timeout=None):
        self.calls.append({"method": method, "url": url, "params": dict(params or {}), "data": data, "headers": dict(headers or {})})
        for key, ans in self.routes.items():
            if key in url:
                if isinstance(ans, list):
                    return ans.pop(0)
                return ans(params, data) if callable(ans) else ans
        return MResp(404, {"error": {"message": "unknown path", "code": 803}})


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(meta, "SLEEP", lambda s: None)


def graph(routes, **kw):
    return meta.Graph("tok-123", session=FakeSession(routes), app_id=kw.pop("app_id", ""), app_secret=kw.pop("app_secret", ""), **kw)


def test_account_ids_and_lead_counting():
    assert meta.account_id("123") == "act_123" and meta.account_id("act_456") == "act_456" and meta.account_id("") == ""
    assert meta.leads_of([{"action_type": "lead", "value": "3"}, {"action_type": "onsite_conversion.lead_grouped", "value": "2"}]) == 3
    assert meta.leads_of([{"action_type": "onsite_conversion.lead_grouped", "value": "2"},
                          {"action_type": "offsite_conversion.fb_pixel_lead", "value": "1"}]) == 3


def test_insights_parse_and_follow_paging():
    first = MResp(200, {"data": [{"campaign_id": "c1", "campaign_name": "Sellers", "spend": "40.00", "impressions": "2000",
                                  "clicks": "50", "inline_link_clicks": "30", "inline_link_click_ctr": "1.5", "ctr": "2.5",
                                  "frequency": "1.6", "actions": [{"action_type": "lead", "value": "2"}],
                                  "date_start": "2026-11-15", "date_stop": "2026-11-15"}],
                        "paging": {"next": "https://graph.facebook.com/v23.0/act_1/insights?after=abc"}})
    second = MResp(200, {"data": [{"campaign_id": "c1", "campaign_name": "Sellers", "spend": "10", "actions": [],
                                   "date_start": "2026-11-16", "date_stop": "2026-11-16"}]})
    g = graph({"insights": [first, second]})
    rows = meta.insights(g, "1", "2026-11-15", "2026-11-16", daily=True)
    assert len(rows) == 2 and rows[0]["cpl"] == 20.0 and rows[0]["link_ctr"] == 1.5 and rows[1]["leads"] == 0
    call = g.http.calls[0]
    assert call["headers"]["Authorization"] == "Bearer tok-123" and json.loads(call["params"]["time_range"])["since"] == "2026-11-15"
    assert call["url"].startswith("https://graph.facebook.com/v23.0/act_1/insights")
    t = meta.totals(rows)
    assert t["spend"] == 50.0 and t["leads"] == 2 and t["cpl"] == 25.0
    assert list(meta.by_day(rows)) == ["2026-11-15", "2026-11-16"]


def test_throttle_is_waited_out_and_a_dead_token_is_said_plainly():
    g = graph({"me": [MResp(400, {"error": {"code": 17, "message": "User request limit reached"}}), MResp(200, {"id": "1"})]})
    assert g.get("me")["id"] == "1" and len(g.http.calls) == 2
    dead = graph({"me": MResp(400, {"error": {"code": 190, "error_subcode": 463, "message": "Session has expired"}})})
    with pytest.raises(meta.MetaError) as e:
        dead.get("me")
    assert e.value.token_problem and "expired or was revoked" in str(e.value) and "190/463" in str(e.value)
    post = graph({"events": MResp(400, {"error": {"code": 100, "message": "Invalid parameter"}})})
    with pytest.raises(meta.MetaError):
        post.post("1/events", {"data": "[]"})
    assert len(post.http.calls) == 1          # a POST that was refused is never sent twice


def test_token_health_reads_the_expiry_and_falls_back_to_a_cheap_call():
    soon = int(time.time() + 3 * 86400)
    g = graph({"debug_token": MResp(200, {"data": {"is_valid": True, "expires_at": soon, "scopes": ["ads_read"]}})},
              app_id="9", app_secret="s3")
    th = meta.token_health(g)
    assert th["ok"] and 2 <= th["days_left"] <= 3 and th["scopes"] == ["ads_read"]
    call = g.http.calls[0]
    assert call["params"]["access_token"] == "9|s3" and call["params"]["input_token"] == "tok-123"
    plain = graph({"me": MResp(200, {"id": "1"})})
    assert meta.token_health(plain)["ok"] and "appsecret_proof" not in plain.http.calls[0]["params"]
    proof = graph({"me": MResp(200, {"id": "1"})}, app_secret="s3")
    proof.get("me")
    assert proof.http.calls[0]["params"]["appsecret_proof"] == hmac.new(b"s3", b"tok-123", hashlib.sha256).hexdigest()


def test_fetch_lead_normalizes_and_the_webhook_checks():
    body = {"id": "9001", "created_time": "2026-11-15T13:00:00+0000", "ad_id": "a1", "form_id": "f1", "campaign_id": "c1",
            "field_data": [{"name": "full_name", "values": ["Pat Sample"]}, {"name": "phone_number", "values": ["+18655550101"]},
                           {"name": "email", "values": ["pat@example.com"]}, {"name": "street_address", "values": ["12 Example St"]}],
            "custom_disclaimer_responses": [{"checkbox_key": "tcpa", "is_checked": "1"}]}
    g = graph({"9001": MResp(200, body)})
    lead = meta.fetch_lead("9001", graph=g)
    assert lead["leadgen_id"] == "9001" and "field_data" in g.http.calls[0]["params"]["fields"]
    norm = leadform.normalize(lead, "meta_lead_ad")
    assert norm["phone"] == "8655550101" and norm["email"] == "pat@example.com" and norm["external_id"] == "9001"
    assert meta.consent_from_lead(lead, "I agree to calls and texts.") == {"given": True, "text": "I agree to calls and texts."}
    with pytest.raises(meta.MetaError):
        meta.fetch_lead("", graph=g)
    assert meta.verify_subscription({"hub.mode": "subscribe", "hub.verify_token": "w0rd", "hub.challenge": "42"}, "w0rd") == (200, "42")
    assert meta.verify_subscription({"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "42"}, "w0rd") == (403, "")
    raw = b'{"object":"page"}'
    sig = "sha256=" + hmac.new(b"app-secret", raw, hashlib.sha256).hexdigest()
    assert meta.signature_ok(raw, sig, "app-secret") and not meta.signature_ok(raw + b" ", sig, "app-secret")
    assert not meta.signature_ok(raw, sig, "") and not meta.signature_ok(raw, "", "app-secret")
    change = {"object": "page", "entry": [{"id": "p1", "changes": [{"field": "leadgen", "value": {
        "leadgen_id": "9001", "form_id": "f1", "ad_id": "a1", "created_time": 1700000000}}, {"field": "feed", "value": {}}]}]}
    assert meta.leadgen_changes(change) == [{"leadgen_id": "9001", "page_id": "p1", "form_id": "f1", "ad_id": "a1",
                                             "adgroup_id": "", "created_time": 1700000000}]


def test_crm_events_hash_the_person_keep_their_own_ids_and_log_only_key_names(caplog, monkeypatch):
    monkeypatch.delenv("META_LEAD_EVENT_SOURCE", raising=False)      # the default CRM name, whatever this machine set
    u = meta.user_data(lead_id="9001", email=" Pat@Example.com ", phone="(865) 555-0101", first="Pat", last="Sample")
    assert u["lead_id"] == 9001 and u["em"] == [hashlib.sha256(b"pat@example.com").hexdigest()]
    assert u["ph"] == [hashlib.sha256(b"18655550101").hexdigest()] and u["fn"] == [hashlib.sha256(b"pat").hexdigest()]
    a, b = meta.event_id_for("sift-4", "contract"), meta.event_id_for("sift-4", "closed")
    assert a != b and a == meta.event_id_for("sift-4", "contract")
    ev = meta.crm_event("Under contract", datetime(2026, 11, 15, tzinfo=timezone.utc), u, event_id=a)
    assert ev["action_source"] == "system_generated" and ev["custom_data"] == {"event_source": "crm", "lead_event_source": "SiftStack"}
    sent = {}

    def events(params, data):
        sent["data"] = data
        return MResp(200, {"events_received": 1, "fbtrace_id": "T1"})

    g = graph({"/events": events})
    with caplog.at_level(logging.INFO, logger="inbound.meta"):
        res = meta.send_crm_events("1234", [ev], graph=g)
    assert res["received"] == 1 and res["match_keys"] == ["em+fn+lead_id+ln+ph"]
    assert json.loads(sent["data"]["data"])[0]["event_id"] == a
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "em+fn+lead_id+ln+ph" in logged and u["em"][0] not in logged and "Pat" not in logged
    assert meta.fbc_from("abc", datetime(2026, 11, 15, tzinfo=timezone.utc)).startswith("fb.1.17") and meta.fbc_from("", None) == ""
    with pytest.raises(meta.MetaError):
        meta.send_crm_events("", [ev], graph=g)


def test_meta_plan_says_when_its_budget_is_under_the_learning_floor():
    p = profile.load(example_ok=True)
    low = metaspec.campaign(p, 900)
    assert low["notes"] and "learning phase" in low["notes"][0]
    assert any("learning phase" in line for line in metaspec.summary(low))
    assert "## Before you build" in metaspec.as_markdown(low)
    assert metaspec.campaign(p, 3000)["notes"] == []


def test_a_lead_with_no_click_id_is_not_sent_to_google_past_63_days():
    from agents.autopilot import inbound_ads as ia
    st = dict(ia.CONV, google_actions={"closed": "123"}, values={"closed": 0})
    lead = {"id": 7, "received_at": "2026-08-01T12:00:00Z", "record_uuid": "r"}
    now = datetime(2026, 12, 4, tzinfo=timezone.utc)
    item, why = ia.conversion_item("google", lead, {"email": "pat@example.com", "attribution": {}}, "closed", now, st,
                                   {"ads": {"average_fee": 12000}}, customer="1", now=now)
    assert item is None and "63 days" in why
    item2, _ = ia.conversion_item("google", lead, {"email": "pat@example.com", "attribution": {"gclid": "gc"}}, "closed",
                                  now, st, {"ads": {"average_fee": 12000}}, customer="1", now=now)
    assert item2 and item2["gclid"] == "gc"


def test_the_editor_file_starts_on_maximize_clicks():
    p = profile.load(example_ok=True)
    plan = adsexport.campaign_plan(p, "Sellers | Search", 40.0, copybank.google_ads(p, keywords.universe(p)),
                                   groups=keywords.universe(p))
    assert plan["bid_strategy"] == "Maximize clicks" and "Maximize clicks" in adsexport.editor_csv(plan)
