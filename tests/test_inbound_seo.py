"""Scout's local SEO wiring: the Business Profile client (src/inbound/gbp.py), the stage helpers in
src/agents/autopilot/inbound_seo.py, and the whole selftest section (stages, releases, workflows) run
through fakes. Zero network; every business, person, street and number is invented.

    .venv/Scripts/python.exe -m pytest tests/test_inbound_seo.py -q -p no:cacheprovider
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from agents.autopilot import inbound_seo as seo  # noqa: E402
from agents.autopilot.policy import Stage  # noqa: E402
from inbound import compliance, gbp, googleapi, reviews  # noqa: E402

NOW = datetime(2026, 12, 4, 15, 40, tzinfo=timezone.utc)
FILES = [SRC / "inbound" / "gbp.py", SRC / "agents" / "autopilot" / "inbound_seo.py",
         SRC / "agents" / "selftest_inbound_seo.py"] + [
    SRC / "agents" / "workflows" / ("%s.py" % n) for n in ("rank_grid", "local_competitors", "seo_audit", "gbp_audit",
                                                          "review_desk", "citation_audit", "schema_markup", "gsc_report")]


@pytest.fixture(autouse=True)
def _sealed(tmp_path, monkeypatch):
    """Nothing here may reach the real inbound history: a day cap read, a topic turn or a mark goes to a
    throwaway folder."""
    monkeypatch.setenv("INBOUND_DATA_DIR", str(tmp_path / "inbound"))
    monkeypatch.delenv("INBOUND_PROFILE_JSON", raising=False)


def stage(kind, **params):
    return Stage(id="s", kind=kind, owner="seo", mode="plan", summary="", schedule=[], presets=[], params=params)


class Resp:
    def __init__(self, status, body=None, text=None):
        self.status_code = status
        self._body = body
        self.text = text if text is not None else ("{}" if body is None else __import__("json").dumps(body))

    def json(self):
        if self._body is None:
            raise ValueError("no JSON")
        return self._body


class OneAnswer:
    """A Google client that answers every call the same way and remembers what it was asked."""

    def __init__(self, resp=None, raise_with=None):
        self.resp, self.raise_with, self.calls = resp, raise_with, []

    def ready(self):
        return True

    def missing(self):
        return []

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw))
        if self.raise_with:
            raise self.raise_with
        return self.resp


# ---------------------------------------------------------------------- source hygiene
def test_no_dash_or_backspace_in_the_sources():
    for f in FILES + [Path(__file__)]:
        raw = f.read_bytes()
        text = raw.decode("utf-8")
        assert chr(0x2014) not in text and chr(0x2013) not in text, f.name
        assert chr(8) not in text, "a backspace byte in %s (the heredoc trap)" % f.name
        assert b"\r" not in raw, "%s has CR line endings" % f.name


# ---------------------------------------------------------------------- the Business Profile client
def test_ids_read_both_spellings():
    assert gbp.ids({"business": {"gbp_location": "accounts/9/locations/8"}}) == ("accounts/9", "locations/8")
    assert gbp.ids({"business": {"gbp_location": "8", "gbp_account": "9"}}) == ("accounts/9", "locations/8")
    assert gbp.ids({"business": {"gbp_location": "locations/8"}}) == ("", "locations/8")
    assert gbp.ids({}) == ("", "")
    assert gbp.v4_path("accounts/9", "locations/8") == "accounts/9/locations/8"
    assert gbp.v4_path("", "locations/8") == ""


def test_reasons_say_what_fixes_it():
    assert "Basic API Access" in gbp.reason_for(403, {"error": {"message": "The caller does not have permission"}})
    assert "turned on" in gbp.reason_for(403, {"error": {"message": "API has not been used in project 7 before"}})
    assert "business.manage" in gbp.reason_for(403, {"error": {"message": "Request had insufficient authentication scopes."}})
    assert "quota" in gbp.reason_for(429, {"error": {"message": "Quota exceeded for quota metric 'Requests'"}})
    assert "rate limit" in gbp.reason_for(429, {"error": {"message": "Too many requests"}})
    assert gbp.CONNECT in gbp.reason_for(401, {})
    assert "gbp_location" in gbp.reason_for(404, {})
    assert "bad readMask" in gbp.reason_for(400, {"error": {"message": "bad readMask"}})


def test_a_failed_call_returns_a_reason_and_never_raises():
    r = gbp.location("locations/1", google=OneAnswer(Resp(403, {"error": {"message": "nope"}})))
    assert r == {"ok": False, "reason": gbp.reason_for(403, {"error": {"message": "nope"}}), "status": 403}
    r = gbp.location("locations/1", google=OneAnswer(raise_with=googleapi.GoogleAuthError("Google refused the sign-in")))
    assert not r["ok"] and r["status"] == 0 and "refused" in r["reason"]
    import requests
    r = gbp.location("locations/1", google=OneAnswer(raise_with=requests.ConnectionError("down")))
    assert not r["ok"] and "could not be reached" in r["reason"]
    r = gbp.location("locations/1", google=OneAnswer(Resp(502, text="<html>bad gateway</html>")))
    assert not r["ok"] and r["status"] == 502
    assert not gbp.reviews("", "locations/1", google=OneAnswer(Resp(200, {})))["ok"]


def test_reads_send_the_documented_parameters():
    g = OneAnswer(Resp(200, {"reviews": [{"reviewId": "x"}], "averageRating": 4.5, "totalReviewCount": 9}))
    r = gbp.reviews("accounts/1", "locations/2", google=g)
    assert r["ok"] and r["total"] == 9 and g.calls[0][1] == gbp.V4 + "accounts/1/locations/2/reviews"
    assert g.calls[0][2]["params"]["orderBy"] == "updateTime desc" and g.calls[0][2]["retries"] == gbp.TRIES
    g = OneAnswer(Resp(200, {"title": "Example"}))
    assert gbp.location("locations/2", google=g)["location"] == {"title": "Example"}
    assert g.calls[0][2]["params"]["readMask"] == gbp.READ_MASK


def test_performance_and_keywords_parse():
    series, totals = gbp.parse_performance({"multiDailyMetricTimeSeries": [{"dailyMetricTimeSeries": [
        {"dailyMetric": "CALL_CLICKS", "timeSeries": {"datedValues": [
            {"date": {"year": 2026, "month": 11, "day": 1}, "value": "4"}, {"date": {"year": 2026, "month": 11, "day": 2}},
            {"date": {"year": 2026, "month": 11}, "value": "9"}]}}]}]})
    assert totals == {"CALL_CLICKS": 4} and series["CALL_CLICKS"] == [("2026-11-01", 4), ("2026-11-02", 0)]
    kws = gbp.parse_keywords({"searchKeywordsCounts": [{"searchKeyword": "b", "insightsValue": {"threshold": "15"}},
                                                       {"searchKeyword": "a", "insightsValue": {"value": "30"}},
                                                       {"searchKeyword": "", "insightsValue": {"value": "1"}}]})
    assert [k["keyword"] for k in kws] == ["a", "b"] and kws[1] == {"keyword": "b", "value": None, "threshold": 15}


def test_writes_validate_before_google_sees_them():
    g = OneAnswer(Resp(200, {"comment": "Thanks", "reviewReplyState": "PENDING"}))
    assert not gbp.reply("accounts/1/locations/2/reviews/3", "", google=g)["ok"]
    assert not gbp.reply("accounts/1/locations/2/reviews/3", "x" * 4097, google=g)["ok"]
    assert not g.calls
    r = gbp.reply("accounts/1/locations/2/reviews/3", "Thanks", google=g)
    assert r["ok"] and r["state"] == "PENDING" and g.calls[0][0] == "PUT" and g.calls[0][2]["json"] == {"comment": "Thanks"}
    body, problems = gbp.post_body("A tip for homeowners.", action_type="LEARN_MORE", url="https://www.example.com/")
    assert not problems and body == {"languageCode": "en-US", "summary": "A tip for homeowners.", "topicType": "STANDARD",
                                     "callToAction": {"actionType": "LEARN_MORE", "url": "https://www.example.com/"}}
    assert gbp.post_body("A tip.", action_type="LEARN_MORE")[1]
    assert gbp.post_body("A tip.", action_type="SELL")[1]
    assert gbp.post_body("A tip.", topic_type="OFFER")[1]
    assert gbp.post_body("", action_type="CALL")[1]


def test_describe_location_and_review_link():
    loc = {"title": "Example Home Buyers", "categories": {"primaryCategory": {"displayName": "Property investment company"}},
           "regularHours": {"periods": [{"openDay": "MONDAY", "openTime": {"hours": 9}, "closeDay": "MONDAY", "closeTime": {"hours": 17}}]},
           "serviceArea": {"places": {"placeInfos": [{"placeName": "Knoxville"}] * 3}},
           "serviceItems": [{"freeFormServiceItem": {"label": {"displayName": "Buying as-is", "description": "Any condition."}}}],
           "metadata": {"placeId": "pid-1"}}
    d = gbp.describe_location(loc)
    assert d["primary_category"] == "Property investment company" and not d["all_day"] and d["hours_days"] == ["MONDAY"]
    assert d["service_areas"] == 3 and d["custom_services"] == [{"name": "Buying as-is", "description": "Any condition."}]
    assert not d["shows_address"] and d["place_id"] == "pid-1"
    assert gbp.review_link({"business": {"place_id": "pid-1"}}) == "https://search.google.com/local/writereview?placeid=pid-1"
    assert gbp.review_link({"business": {"place_id": "pid-1", "review_link": "https://g.page/r/X/review"}}) == "https://g.page/r/X/review"
    assert gbp.review_link({}) == ""


# ---------------------------------------------------------------------- the stage helpers
def test_settings_lay_the_block_over_the_defaults():
    st = seo.settings(stage("rankgrid", size=5, keywords=["a"]), "rankgrid")
    assert st["size"] == 5 and st["keywords"] == ["a"] and st["max_searches"] == 150
    assert seo.settings(None, "citations") == {"max_searches": 20, "phone_search": True}


def test_block_problems_catch_typos_and_bad_values():
    assert any("did you mean max_searches" in x for x in seo.block_problems(stage("rankgrid", max_serches=9)))
    assert any("odd" in x for x in seo.block_problems(stage("rankgrid", size=8)))
    assert any("zoom" in x for x in seo.block_problems(stage("rankgrid", zoom=3)))
    assert any("true or false" in x for x in seo.block_problems(stage("reviewasks", reminder="yes")))
    assert any("one of" in x for x in seo.block_problems(stage("reviewwatch", source="yelp")))
    assert any("pages maps" in x for x in seo.block_problems(stage("gbpposts", pages={"nope": "/x"})))
    assert seo.block_problems(stage("gscreport", days=90, top=3, daily_usd=1)) == []
    assert seo.block_problems(stage("mail", anything=1)) == []


def test_categories_of_reads_both_shapes():
    assert seo.categories_of({"type": "Real estate consultant", "types": ["Real estate consultant", "Property investment company"]}) == \
        ["Real estate consultant", "Property investment company"]
    assert seo.categories_of({"type": ["Property investment company"]}) == ["Property investment company"]
    assert seo.categories_of({}) == []


def test_category_advice_never_suggests_a_made_up_or_risky_category():
    a = seo.category_advice(["Foreclosure service"], [["Real estate consultant", "Property investment company"], ["Real estate consultant"]])
    assert a["suggest"] == "Property investment company" and a["risky"] and "Foreclosure service" in a["risky"][0][0]
    b = seo.category_advice([], [])
    assert b["suggest"] == "Property investment company"
    c = seo.category_advice(["Real estate agency"], [["Real estate agency"], ["Real estate consultant"]])
    assert c["suggest"] == "Real estate consultant" and any("advises sellers" in x for x in c["lines"])
    d = seo.category_advice(["Property investment company"], [["Foreclosure service"], ["Property management company"]])
    assert d["suggest"] == "Property management company"
    for adv in (a, b, c, d):
        assert adv["suggest"] not in seo.NOT_CATEGORIES and adv["suggest"].lower() not in seo.RISKY
        assert any("There is no Real estate investor" in x for x in adv["lines"])


def test_area_phrase_and_first_name():
    assert seo.area_phrase({"service_area": {"counties": ["Knox", "Blount County"]}}) == "Knox and Blount counties"
    assert seo.area_phrase({"service_area": {"counties": ["Knox"]}}) == "Knox County"
    assert seo.area_phrase({"service_area": {"cities": ["Maryville"]}}) == "Maryville"
    assert seo.area_phrase({}) == "our area"
    assert seo.first_name({"first_name": "PAT"}) == "Pat"
    assert seo.first_name({"first_name": "J"}) == ""
    assert seo.first_name({"first_name": "", "company": "Sample Holdings LLC"}) == ""
    assert seo.first_name({"first_name": "Sample Trust"}) == ""
    assert seo.first_name({"first_name": "McKay"}) == "McKay"


def test_seller_email_and_consent():
    owner = {"first_name": "Lee", "last_name": "Demo", "emails": [{"email": "inbox4471@example.com"}, "LEE.DEMO@example.com"]}
    assert seo.seller_email(owner) == "lee.demo@example.com"
    assert seo.seller_email({"first_name": "Lee", "last_name": "Demo", "emails": ["inbox4471@example.com"]}) == ""
    rec = {"tags": [{"title": "Text Consent"}]}
    assert seo.has_consent(rec, {}, ["text consent"], [])
    assert seo.has_consent({}, {"Texting Consent": "2026-12-01"}, [], ["Texting Consent"])
    assert seo.has_consent({}, {"Texting Consent": "Yes"}, [], ["texting consent"])
    assert not seo.has_consent({}, {"Texting Consent": "no"}, [], ["Texting Consent"])
    assert not seo.has_consent({}, {}, ["Text Consent"], ["Texting Consent"])
    nums = [{"number": "8650000101", "tier": "Dial Second", "status": "UNKNOWN"},
            {"number": "8650000102", "tier": "Dial First", "status": "UNKNOWN"},
            {"number": "8650000103", "tier": "", "status": "CORRECT"}]
    assert seo.best_number(nums) == "8650000103" and seo.best_number(nums[:2]) == "8650000102"
    assert seo.email_subject("Example Home Buyers") == "Thank you from Example Home Buyers"
    assert seo.email_subject("Example Cash Buyers") == "Thank you"


def test_every_ask_passes_the_rules_and_carries_the_link():
    link = "https://g.page/r/CExampleCode/review"
    for first in ("Pat", ""):
        for medium in ("sms", "email"):
            for step in ("first", "reminder"):
                for key in ("a", "b", "c", "d", "e"):
                    text, subject, problems = seo.ask_text(first, "Sam", link, "Example Home Buyers", medium, step, key)
                    assert not problems, (first, medium, step, key, problems)
                    assert link in text and "star" not in text.lower()
                    assert not first and text.startswith("Hi,") or first and "Pat" in text
                    assert (medium == "sms") == text.endswith("Reply stop to opt out.")
                    assert bool(subject) == (medium == "email")


def test_the_ask_schedule():
    st = seo.settings(None, "reviewasks")
    closed = NOW - timedelta(days=1)
    assert seo._step({}, closed, NOW, st) == ("first", "")
    assert seo._step({}, NOW - timedelta(days=20), NOW, st)[1].startswith("closed more than 14 days")
    asked = {"first": (NOW - timedelta(days=3)).isoformat()}
    assert seo._step(asked, closed, NOW, st) == ("", "")
    asked = {"first": (NOW - timedelta(days=6)).isoformat()}
    assert seo._step(asked, closed, NOW, st) == ("reminder", "")
    asked = {"first": (NOW - timedelta(days=9)).isoformat()}
    assert seo._step(asked, closed, NOW, st)[1].startswith("the reminder window")
    assert seo._step(dict(asked, reminder=NOW.isoformat()), closed, NOW, st) == ("", "")


def test_every_post_template_passes_the_post_rules():
    p = {"business": {"name": "Example Home Buyers", "site": "https://www.example.com"},
         "service_area": {"counties": ["Knox", "Blount"], "cities": ["Knoxville"]}}
    st = seo.settings(None, "gbpposts")
    for topic in list(seo.POST_TOPICS) + ["story"]:
        d = seo.post_draft(topic, p, st, allow_model=False, city="Maryville")
        assert not compliance.blocking(compliance.check(d["summary"], "gbp_post", extra={"has_cta_button": True})), topic
        assert not d["problems"] and d["source"] == "template" and d["action_type"] == "LEARN_MORE"
        assert "utm_source=gbp" in d["url"] and "utm_medium=organic" in d["url"] and "utm_campaign=gbp_post" in d["url"]
        assert d["url"].startswith("https://www.example.com/?")
    d = seo.post_draft("as_is", {"business": {"name": "X"}, "service_area": {}}, st, allow_model=False)
    assert d["action_type"] == "CALL" and not d["url"] and d["notes"]


def test_post_url_follows_the_block():
    p = {"business": {"site": "https://www.example.com/"}}
    assert seo.post_url(p, {"pages": {"as_is": "/sell-as-is"}}, "as_is").startswith("https://www.example.com/sell-as-is?utm_source=gbp")
    assert seo.post_url(p, {"url": "https://www.example.com/start"}, "tenants").startswith("https://www.example.com/start?")
    assert seo.post_url({"business": {}}, {}, "as_is") == ""


def test_reply_helpers():
    assert seo._reviewer("A Google User") == "" and seo._reviewer("J") == "" and seo._reviewer("Pat Sample") == "Pat Sample"
    assert seo.tidy_reply("Thank you, there. It was a pleasure.") == "Thank you. It was a pleasure."
    assert seo.tidy_reply("there, we're sorry this happened.") == "We're sorry this happened."
    for stars in (1, 2, 3, 4, 5):
        d = seo.reply_draft({"author": "Pat Sample", "rating": stars, "text": "ok"}, "Example Home Buyers", "Sam", allow_model=False)
        assert not d["problems"] and "Sample" not in d["text"]
        assert not reviews.check_reply(d["text"], {"author": "Pat Sample"})


def test_site_changes_compare_on_counts_masked():
    assert seo._mask("3 of 5 images have no alt text") == "# of # images have no alt text"
    assert seo._mask("no H1") == "no H1"
    prev = {"issues": {"# of # images have no alt text": 1}, "site": [], "examples": {"# of # images have no alt text": "1 of 2 images have no alt text"}}
    cur = {"issues": {"no H1": 1}, "site": [], "examples": {"no H1": "no H1"}}
    assert seo.site_changes(prev, cur) == (["no H1"], ["1 of 2 images have no alt text"])
    assert seo.site_changes(None, cur) == ([], [])


def test_business_days_since():
    wed = datetime(2026, 12, 2, 18, tzinfo=timezone.utc)
    assert seo.business_days_since(wed, datetime(2026, 12, 4, 15, tzinfo=timezone.utc)) == 2
    assert seo.business_days_since(wed, datetime(2026, 12, 7, 15, tzinfo=timezone.utc)) == 3
    assert seo.business_days_since(None, NOW) == 0


# ---------------------------------------------------------------------- the whole section
class Checks:
    def __init__(self):
        self.passed, self.failed = [], []

    def __call__(self, ok, msg):
        (self.passed if ok else self.failed).append(msg)


def test_the_selftest_section(tmp_path):
    from agents import selftest_inbound_seo
    check = Checks()
    selftest_inbound_seo.run(check, tmp_path)
    assert not check.failed, "\n".join(check.failed)
    assert len(check.passed) >= 100, "only %d checks ran" % len(check.passed)


def test_remys_planned_topics_feed_the_weekly_post():
    from inbound import history, profile as prof
    p = prof.load(example_ok=True)
    rid = history.add_draft("post_topic", "How a cash offer is worked out",
                            {"post_id": "post_cash_offer", "topic": "How a cash offer is worked out",
                             "angle": "The three numbers behind every cash offer.", "cta": "LEARN_MORE", "place": "Knoxville"})
    history.add_draft("post_topic", "not from the bank", {"post_id": "unknown_topic", "topic": "x"})
    rows = seo.planned_topics(2)
    assert [r["id"] for r in rows] == [rid]
    post = seo.plan_post(rows[0], p, seo.settings(stage("gbpposts"), "gbpposts"), allow_model=False)
    assert post["planned_topic"] == rid and post["title"] == "How a cash offer is worked out"
    assert post["action_type"] == "LEARN_MORE" and not post["problems"]
    assert seo.planned_topics(0) == []
    history.set_draft(rid, "used")
    assert seo.planned_topics(2) == []
