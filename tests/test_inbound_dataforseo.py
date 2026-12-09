"""The DataForSEO client (src/inbound/dataforseo.py): the envelope, money, caps, retries and each helper's shape.
Zero network: a fake transport answers every call."""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from inbound import dataforseo as dfs  # noqa: E402


def envelope(items=None, *, cost=0.002, code=20000, task_code=20000, result=None, message="Ok."):
    res = result if result is not None else [{"items": items or []}]
    return {"status_code": code, "status_message": message, "cost": cost,
            "tasks": [{"status_code": task_code, "status_message": message, "cost": cost, "result": res}]}


class FakeHTTP:
    def __init__(self, answers):
        self.answers = answers            # path suffix -> list of (status, dict) or one (status, dict)
        self.calls = []

    def __call__(self, method, url, headers, body, timeout):
        path = url.split("/v3/", 1)[1]
        self.calls.append({"method": method, "path": path, "headers": headers,
                           "body": json.loads(body.decode("utf-8")) if body else None})
        ans = self.answers[path]
        if isinstance(ans, list):
            ans = ans.pop(0)
        status, j = ans
        return status, json.dumps(j).encode("utf-8")


def make(answers, **kw):
    http = FakeHTTP(answers)
    kw.setdefault("sleep", lambda s: None)
    return dfs.Client("login@example.com", "secret-pass", http=http, **kw), http


def test_no_credentials_means_not_ready_and_no_call(monkeypatch):
    monkeypatch.delenv("DATAFORSEO_LOGIN", raising=False)
    monkeypatch.delenv("DATAFORSEO_PASSWORD", raising=False)
    assert dfs.ready() is False and dfs.client() is None
    c = dfs.Client(http=lambda *a: pytest.fail("no call without credentials"))
    with pytest.raises(dfs.Budget):
        c.maps("we buy houses", 35.96, -83.92)


def test_basic_auth_header_and_cost_booked():
    booked = []
    c, http = make({"serp/google/maps/live/advanced": (200, envelope([], cost=0.002))},
                   on_cost=lambda path, usd: booked.append((path, usd)))
    c.maps("we buy houses", 35.96, -83.92)
    auth = http.calls[0]["headers"]["Authorization"]
    assert auth == "Basic " + base64.b64encode(b"login@example.com:secret-pass").decode()
    assert c.spent == pytest.approx(0.002) and booked == [("serp/google/maps/live/advanced", 0.002)]


def test_maps_sends_a_zoom_coordinate_search_places_false_and_plus_encoded():
    c, http = make({"serp/google/maps/live/advanced": (200, envelope([]))})
    c.maps("cash + fast home buyers", 35.9606, -83.9207, zoom=14, depth=20)
    task = http.calls[0]["body"][0]
    assert task["location_coordinate"] == "35.9606000,-83.9207000,14z"
    assert task["search_places"] is False and "%2B" in task["keyword"] and task["depth"] == 20


def test_maps_items_come_back_in_the_serpapi_shape():
    item = {"type": "maps_search", "rank_group": 2, "title": "Sample Home Buyers", "place_id": "PID1", "cid": 123,
            "rating": {"value": 4.8, "votes_count": 121}, "category": "Real estate agency",
            "additional_categories": ["Real estate investor"], "address": "1 Example St", "phone": "(865) 555-0101",
            "url": "https://sample.example.com/", "domain": "sample.example.com", "latitude": 35.9, "longitude": -83.9,
            "total_photos": 40, "is_claimed": False, "work_hours": {"timetable": {"monday": []}}}
    c, _ = make({"serp/google/maps/live/advanced": (200, envelope([item]))})
    row = c.maps("we buy houses", 35.96, -83.92)[0]
    assert row["position"] == 2 and row["title"] == "Sample Home Buyers" and row["data_cid"] == "123"
    assert row["reviews"] == 121 and row["rating"] == 4.8 and row["types"] == ["Real estate agency", "Real estate investor"]
    assert row["website"] == "https://sample.example.com/" and row["photos_count"] == 40
    assert row["claimed"] is False, "a false is kept as false (the reason the .ai suffix is never used)"


def test_a_failed_task_raises_even_on_http_200():
    c, _ = make({"serp/google/maps/live/advanced": (200, envelope([], task_code=40501, message="invalid field"))})
    with pytest.raises(dfs.DataForSEOError) as e:
        c.maps("x", 1, 1)
    assert e.value.code == 40501 and not e.value.stop


def test_no_money_stops_without_retry():
    c, http = make({"serp/google/maps/live/advanced": [(200, envelope([], code=40210, message="insufficient funds"))]})
    with pytest.raises(dfs.DataForSEOError) as e:
        c.maps("x", 1, 1)
    assert e.value.stop and len(http.calls) == 1


def test_a_rate_limit_is_retried_then_succeeds():
    c, http = make({"serp/google/maps/live/advanced": [(200, envelope([], code=40202, message="rate limit")),
                                                        (200, envelope([]))]})
    assert c.maps("x", 1, 1) == [] and len(http.calls) == 2


def test_a_dropped_connection_is_retried_and_then_named():
    good = FakeHTTP({"serp/google/maps/live/advanced": (200, envelope([]))})
    seen, waits = [], []

    def flaky(method, url, headers, body, timeout):
        seen.append(url)
        if len(seen) == 1:
            raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
        return good(method, url, headers, body, timeout)
    c = dfs.Client("login@example.com", "secret-pass", http=flaky, sleep=waits.append)
    assert c.maps("x", 1, 1) == [] and len(seen) == 2 and waits == [5], "one drop, one wait, then the answer"

    def dead(*a):
        raise OSError("network is unreachable")
    c2 = dfs.Client("login@example.com", "secret-pass", http=dead, sleep=lambda s: None)
    with pytest.raises(dfs.DataForSEOError) as e:
        c2.maps("x", 1, 1)
    assert "connection dropped" in str(e.value) and not e.value.stop


def test_no_results_is_empty_not_an_error():
    c, _ = make({"serp/google/organic/live/advanced": (200, envelope(task_code=40102, result=None, message="no search results"))})
    assert c.organic("a very rare search") == {"organic": [], "paa": [], "related": [], "ai_overview": False}


def test_the_run_cap_refuses_before_paying():
    c, http = make({"backlinks/summary/live": (200, envelope(result=[{"target": "a.example", "rank": 30}], cost=0.024036))},
                   max_usd=0.03)
    c.backlinks_summary("https://www.a.example/path")
    assert http.calls[0]["body"][0]["target"] == "a.example"
    with pytest.raises(dfs.Budget):
        c.backlinks_summary("b.example")
    assert len(http.calls) == 1


def test_on_call_hook_can_refuse():
    def refuse(path, est):
        raise dfs.Budget("day cap")
    c, http = make({}, on_call=refuse)
    with pytest.raises(dfs.Budget):
        c.lighthouse("https://example.com/")
    assert http.calls == []


def test_organic_reads_people_also_ask_related_and_ai_overview():
    items = [
        {"type": "organic", "rank_group": 1, "url": "https://example.org/a", "domain": "example.org", "title": "A",
         "description": "d"},
        {"type": "people_also_ask", "items": [
            {"title": "How do I sell an inherited house?", "expanded_element": [
                {"url": "https://example.org/b", "domain": "example.org", "description": "You start with probate."}]}]},
        {"type": "related_searches", "items": ["sell inherited house fast", "probate house sale"]},
        {"type": "ai_overview"}]
    c, http = make({"serp/google/organic/live/advanced": (200, envelope(items))})
    out = c.organic("sell inherited house", location_code=1026036, paa_clicks=1)
    assert out["organic"][0]["rank"] == 1 and out["paa"][0]["question"].startswith("How do I sell")
    assert out["related"] == ["sell inherited house fast", "probate house sale"] and out["ai_overview"] is True
    task = http.calls[0]["body"][0]
    assert task["location_code"] == 1026036 and task["people_also_ask_click_depth"] == 1


def test_organic_at_a_point_takes_a_radius():
    c, http = make({"serp/google/organic/live/advanced": (200, envelope([]))})
    c.organic("we buy houses", lat=35.96, lng=-83.92, radius_m=15000)
    assert http.calls[0]["body"][0]["location_coordinate"] == "35.9600000,-83.9200000,15000"


def test_domain_intersection_needs_two_targets_and_reads_per_target_counts():
    c, http = make({"backlinks/domain_intersection/live": (200, envelope([
        {"domain_intersection": {"1": {"target": "chamber.example", "rank": 44, "backlinks": 3, "backlinks_spam_score": 2},
                                 "2": {"target": "chamber.example", "rank": 44, "backlinks": 1}}}]))})
    assert c.domain_intersection(["a.example"]) == [] and http.calls == []
    rows = c.domain_intersection(["a.example", "b.example"], exclude=["ours.example"])
    assert rows == [{"domain": "chamber.example", "rank": 44, "spam_score": 2,
                     "backlinks": {"a.example": 3, "b.example": 1}, "nofollow_share": None}]
    body = http.calls[0]["body"][0]
    assert body["targets"] == {"1": "a.example", "2": "b.example"} and body["exclude_targets"] == ["ours.example"]


def test_domain_intersection_reads_the_nofollow_share_across_targets():
    c, _ = make({"backlinks/domain_intersection/live": (200, envelope([
        {"domain_intersection": {"1": {"target": "linkfarm.example", "rank": 12, "backlinks": 9,
                                       "referring_pages": 6, "referring_pages_nofollow": 5},
                                 "2": {"target": "linkfarm.example", "rank": 12, "backlinks": 4,
                                       "referring_pages": 4, "referring_pages_nofollow": 3}}}]))})
    row = c.domain_intersection(["a.example", "b.example"])[0]
    assert row["nofollow_share"] == 0.8, "8 of the 10 linking pages are nofollow"


def test_search_volume_leaves_out_keywords_google_gives_no_number():
    c, http = make({"keywords_data/google_ads/search_volume/live": (200, envelope(result=[
        {"keyword": "we buy houses knoxville", "search_volume": 210, "cpc": 18.5, "competition": "HIGH",
         "competition_index": 90, "monthly_searches": [{"year": 2026, "month": 11, "search_volume": 200}]},
        {"keyword": "sample home buyers", "search_volume": None}], cost=0.09))})
    out = c.search_volume(["We Buy Houses Knoxville", "sample home buyers"], location_code=1026036)
    assert out == {"we buy houses knoxville": {"volume": 210, "cpc": 18.5, "competition": "HIGH",
                                               "competition_index": 90,
                                               "monthly": [{"year": 2026, "month": 11, "volume": 200}]}}
    assert http.calls[0]["body"][0]["location_code"] == 1026036


def test_keyword_ideas_rows_say_they_are_national():
    c, _ = make({"dataforseo_labs/google/keyword_ideas/live": (200, envelope([
        {"keyword": "sell house as is", "keyword_info": {"search_volume": 2400, "cpc": 9.1, "competition": 0.4},
         "keyword_properties": {"keyword_difficulty": 31}, "search_intent_info": {"main_intent": "transactional"}}]))})
    row = c.keyword_ideas(["sell house as is"], limit=50)[0]
    assert row == {"keyword": "sell house as is", "volume": 2400, "cpc": 9.1, "competition": 0.4, "difficulty": 31,
                   "intent": "transactional", "scope": "country"}


def test_known_location_codes_need_no_call():
    c, http = make({})
    assert c.location_code("Knox County, Tennessee, United States") == 9059359
    assert c.location_code("Knoxville,Tennessee,United States") == 1026036 and http.calls == []


def test_lighthouse_scores_are_whole_numbers():
    c, _ = make({"on_page/lighthouse/live/json": (200, envelope(result=[{"categories": {
        "performance": {"score": 0.91}, "accessibility": {"score": 1}, "best-practices": {"score": 0.78},
        "seo": {"score": 0.92}}}], cost=0.005))})
    assert c.lighthouse("https://example.com/") == {"url": "https://example.com/", "performance": 91,
                                                     "accessibility": 100, "best_practices": 78, "seo": 92}


def test_the_spendcap_hooks_refuse_past_the_dataforseo_day_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("INBOUND_DATA_DIR", str(tmp_path / "inbound"))
    monkeypatch.setenv("INBOUND_DATAFORSEO_DAILY_USD", "0.05")
    from inbound import spendcap
    on_call, on_cost = spendcap.dataforseo_hooks("test")
    on_call("x", 0.03)
    on_cost("x", 0.03)
    assert spendcap.dataforseo_today() == pytest.approx(0.03)
    with pytest.raises(dfs.Budget):
        on_call("x", 0.03)


def test_a_search_google_cannot_take_never_fails_the_volume_batch():
    """Live 2026-12-08: one 11-word question failed the whole batch (40501) and 979 of 988 searches lost their
    number. Keywords over 10 words or 80 characters are never sent, and the rest are still measured."""
    long_q = "how much will a cash buyer pay for my house in knoxville tennessee"
    c, http = make({"keywords_data/google_ads/search_volume/live": (200, envelope(result=[
        {"keyword": "we buy houses knoxville", "search_volume": 390, "cpc": 21.5, "competition": "HIGH",
         "competition_index": 90, "monthly_searches": []},
        {"keyword": "sell my house fast knoxville", "search_volume": 170}], cost=0.09))})
    got = c.search_volume(["We buy houses Knoxville", "sell my house fast knoxville", long_q, "x" * 81],
                          location_code=9059359)
    sent = http.calls[0]["body"][0]["keywords"]
    assert long_q not in sent and "x" * 81 not in sent and len(sent) == 2
    assert got["we buy houses knoxville"]["volume"] == 390 and got["sell my house fast knoxville"]["volume"] == 170
    assert c.volume_skipped == [long_q, "x" * 81]
    assert dfs.ads_keyword("cash buyers? near me!") == "cash buyers near me"
    assert dfs.ads_keyword(long_q) == ""


def test_an_internal_search_engine_error_is_tried_again():
    """Live 2026-12-08: 4 results-page reads came back 40101 "Internal SE Server Error"; a second try is free."""
    c, http = make({"serp/google/organic/live/advanced": [
        (200, envelope(task_code=40101, message="Internal SE Server Error.", cost=0)),
        (200, envelope([{"type": "organic", "rank_group": 1, "url": "https://a.example.com/", "domain": "a.example.com",
                         "title": "A", "description": "a"}]))]})
    out = c.organic("we buy houses knoxville", location_code=1026036)
    assert len(http.calls) == 2 and out["organic"][0]["domain"] == "a.example.com"


def test_a_google_redirect_result_reads_its_site_from_the_breadcrumb():
    """Live 2026-12-08: every organic url was https://google.com/goto?url=... with domain google.com, so a results
    check counted 9 of 9 as directories. The breadcrumb and site name carry the real site; url_exact says the
    page's own address is unknown, so nothing fetches it."""
    sep = " " + chr(0x203A) + " "
    items = [
        {"type": "organic", "rank_group": 1, "url": "https://google.com/goto?url=CAESabc", "domain": "google.com",
         "breadcrumb": "https://www.sample-guide.example" + sep + "blog" + sep + "taxes", "website_name": "Sample Guide",
         "title": "Taxes on an inherited house"},
        {"type": "organic", "rank_group": 2, "url": "https://google.com/goto?url=CAESdef", "domain": "google.com",
         "breadcrumb": "580+ views  ·  2 years ago", "website_name": "YouTube · A Channel", "title": "A video"},
        {"type": "organic", "rank_group": 3, "url": "https://plain.example.org/page", "domain": "plain.example.org",
         "title": "A plain result"}]
    c, _ = make({"serp/google/organic/live/advanced": (200, envelope(items))})
    org = c.organic("how is inherited property taxed", location_code=1026036)["organic"]
    assert [(r["domain"], r["url_exact"]) for r in org] == [
        ("www.sample-guide.example", False), ("www.youtube.com", False), ("plain.example.org", True)]
    assert org[0]["url"] == "https://www.sample-guide.example/" and org[2]["url"] == "https://plain.example.org/page"


def test_the_module_never_uses_the_ai_suffix_and_holds_no_dash():
    text = (ROOT / "src" / "inbound" / "dataforseo.py").read_text(encoding="utf-8")
    assert "/live.ai" not in text and "advanced.ai" not in text
    assert chr(0x2014) not in text and chr(0x2013) not in text
