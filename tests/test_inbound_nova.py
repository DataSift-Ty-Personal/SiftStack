"""Nova's wiring: the lead intake, the inbound hook and its routes, the landing page rubric and brief, the
speed-to-lead clock and the weekly scoreboard, and the budget math. Zero network: every outside client is a
fake (the CRM is always injected, so a real key on the machine is never used), every path is a temp folder,
and every person, street and number is invented (numbers on the 555 exchange)."""
import hashlib
import hmac
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

NOW = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)          # Monday 10:00am Eastern
ENV = ("INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "INBOUND_HOOK_SECRET", "META_APP_SECRET", "META_VERIFY_TOKEN",
       "INBOUND_GOOGLE_FORM_KEY", "INBOUND_HOOK_MAX_BYTES", "REISIFT_API_KEY", "ANTHROPIC_API_KEY", "INBOUND_PAGESPEED")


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
    monkeypatch.setattr(config, "SLACK_SALES_CHANNEL", "CSALES")
    monkeypatch.setattr(config, "SLACK_VOICE", "plain")
    monkeypatch.setattr(config, "SLACK_LAYOUT", "classic")
    monkeypatch.setattr(config, "MODE", "dry")
    monkeypatch.setattr(config, "LIVE_STAGES", frozenset())
    store.init()
    return tmp_path


@pytest.fixture()
def kinds():
    from agents import selftest_inbound_nova as s
    state = s.register()
    yield
    s.unregister(state)


def _pol(speed_mode="plan"):
    from agents import selftest_inbound_nova as s
    from agents.autopilot import policy
    return policy.parse(s._pb(speed_mode), s.EMPLOYEES)


def _lead(payload, src="website", nums=None):
    from inbound import intake, leadform, roi
    s = intake.source_form(src)
    lead = leadform.normalize(intake._aliases(dict(payload), s), s)
    ch, ev = roi.channel_of(intake.view(lead), nums or {})
    ch, ev = intake._tracker(payload, s, ch, ev)
    return intake.detail_of(intake.view(lead), ch, ev)


# ---------------------------------------------------------------------- channel detail
@pytest.mark.parametrize("payload, src, nums, want", [
    ({"name": "Pat Sample", "phone": "8655550142", "gclid": "Cj0"}, "website", None, "google_ads"),
    ({"name": "Pat", "landing_url": "https://www.example.com/?utm_source=google&utm_medium=organic&utm_campaign=gbp-profile"},
     "website", None, "gbp_web"),
    ({"customer_name": "Pat", "customer_phone_number": "8655550142", "tracking_phone_number": "8655550188"}, "callrail",
     {"8655550188": "gbp"}, "gbp_call"),
    ({"customer_name": "Pat", "customer_phone_number": "8655550142", "source": "Google My Business"}, "callrail", None, "gbp_call"),
    ({"name": "Pat", "referrer": "https://chatgpt.com/"}, "website", None, "ai_referral"),
    ({"name": "Pat", "referrer": "https://www.bing.com/search?q=x"}, "website", None, "bing_apple"),
    ({"name": "Pat", "referrer": "https://maps.apple.com/place"}, "website", None, "bing_apple"),
    ({"name": "Pat", "referrer_domain": "www.yelp.com"}, "website", None, "directory"),
    ({"name": "Pat", "utm_source": "youtube", "utm_medium": "video_organic"}, "website", None, "youtube_organic"),
    ({"name": "Pat", "how_did_you_hear": "a friend told me"}, "website", None, "referral"),
    ({"name": "Pat", "how_did_you_hear": "found you on google maps"}, "website", None, "gbp_web"),
    ({"full_name": "Pat Sample", "leadgen_id": "L1", "field_data": [{"name": "phone_number", "values": ["8655550142"]}]},
     "meta", None, "meta"),
    ({"name": "Pat", "landing_url": "https://www.example.com/sell"}, "website", None, "website"),
])
def test_channel_detail_splits_the_measurement_channels(payload, src, nums, want):
    detail, evidence = _lead(payload, src, nums)
    assert detail == want and evidence


def test_upgraded_credit_says_why():
    assert _lead({"name": "Pat", "referrer": "https://maps.apple.com/x"})[1] == "referred by maps.apple.com"
    assert _lead({"name": "Pat", "referrer_domain": "yelp.com"})[1] == "referred by yelp.com"


def test_labels_and_tags():
    from inbound import intake
    assert intake.tag_for("gbp_call") == "Inbound - GBP Call" and intake.detail_label("bing_apple") == "Bing or Apple Maps"
    assert intake.tag_for("billboard") == "Inbound - Billboard" and intake.detail_label("billboard") == "Billboard"
    assert intake.source_form("CallRail") == "call_tracking" and intake.source_form("facebook") == "meta_lead_ad"


def test_field_values_and_note_carry_the_evidence():
    from inbound import intake, leadform
    lead = leadform.normalize({"name": "Pat Sample", "phone": "8655550142", "address": "1 Example St", "gclid": "Cj0",
                               "utm_campaign": "knox-sellers", "tracking_number": "8655550188",
                               "how_did_you_hear": "Google", "landing_url": "https://www.example.com/sell",
                               "consent": {"given": True, "text": "I agree to receive calls and texts"}}, "website")
    lead.update(channel_detail="google_ads", channel_label="Google Ads", evidence="click id from Google Ads")
    vals = intake.field_values(lead)
    assert vals["Lead Channel"] == "Google Ads" and vals["Lead Click ID"] == "gclid Cj0"
    assert vals["Lead Number Dialed"] == "(865) 555-0188" and vals["Lead Heard About"] == "Google"
    assert vals["Deal Channel"] == vals["Lead Generated By"] == "Inbound: Google Ads"
    note = intake.note_text(lead, 7)
    assert "gclid Cj0" in note and "number dialed (865) 555-0188" in note and 'heard about us: "Google"' in note
    assert chr(0x2014) not in note and chr(0x2013) not in note


def test_caller_id_text_is_not_a_name():
    from inbound import intake
    lead = {"first_name": "WIRELESS", "last_name": "CALLER"}
    intake._clean_name(lead)
    assert lead["first_name"] == "" and lead["name_note"]
    lead = {"first_name": "PAT", "last_name": "SAMPLE"}
    intake._clean_name(lead)
    assert (lead["first_name"], lead["last_name"]) == ("Pat", "Sample")


def test_untrusted_text_is_made_safe():
    from inbound import intake
    assert intake._say("Roof <b>leaks</b> <!channel> bad") == "Roof leaks bad"


def test_payload_from_text():
    from agents.workflows import inbound_lead
    p = inbound_lead.payload_from_text("name: Pat Sample\nphone: 865-555-0142\naddress: 1 Example St\nheard about: a sign")
    assert p["name"] == "Pat Sample" and p["heard_about"] == "a sign" and p["address"] == "1 Example St"
    q = inbound_lead.payload_from_text("Call Pat at (865) 555-0143 about the house, pat@example.com")
    assert q["phone"] == "(865) 555-0143" and q["email"] == "pat@example.com"
    assert inbound_lead.payload_from_text('{"name": "Lee"}') == {"name": "Lee"}


def test_lead_manager_reuses_the_playbook(kinds):
    from inbound import intake
    assert intake.lead_manager(_pol()) == ("lm-1", "Emerson")
    assert intake.lead_manager(object()) == ("", "")


# ---------------------------------------------------------------------- the hook
def test_hook_parses_json_forms_and_multipart():
    from inbound import hook
    assert hook.parse_body(b'{"name": "Pat"}') == [{"name": "Pat"}]
    assert hook.parse_body(b'[{"a": 1}, {"b": 2}]') == [{"a": 1}, {"b": 2}]
    assert hook.parse_body(b"first_name=Pat&phone=8655550142") == [{"first_name": "Pat", "phone": "8655550142"}]
    mp = (b"--XyZ\r\nContent-Disposition: form-data; name=\"first_name\"\r\n\r\nPat\r\n--XyZ\r\n"
          b"Content-Disposition: form-data; name=\"phone\"\r\n\r\n8655550142\r\n--XyZ--\r\n")
    assert hook.parse_body(mp, "multipart/form-data; boundary=XyZ") == [{"first_name": "Pat", "phone": "8655550142"}]
    assert hook.parse_body(b"<<nothing>>") is None and hook.parse_body(b"") is None


def test_hook_meta_signature_and_split(monkeypatch):
    from inbound import hook
    body = json.dumps({"object": "page", "entry": [{"id": "9", "changes": [
        {"field": "leadgen", "value": {"leadgen_id": "L1"}}, {"field": "feed", "value": {}}]}]}).encode()
    items, ignored = hook.deliveries("website", hook.parse_body(body))
    assert items == [("meta", {"leadgen_id": "L1", "page_id": "9"})] and ignored == 1
    monkeypatch.delenv("META_APP_SECRET", raising=False)
    assert hook.meta_signature_ok({}, body) == (True, "")
    monkeypatch.setenv("META_APP_SECRET", "s")
    good = "sha256=" + hmac.new(b"s", body, hashlib.sha256).hexdigest()
    assert hook.meta_signature_ok({"X-Hub-Signature-256": good}, body)[0]
    assert not hook.meta_signature_ok({"X-Hub-Signature-256": "sha256=00"}, body)[0]
    assert not hook.meta_signature_ok({}, body)[0]


def test_hook_verify(monkeypatch):
    from inbound import hook
    monkeypatch.setenv("INBOUND_HOOK_SECRET", "hook")
    monkeypatch.delenv("META_VERIFY_TOKEN", raising=False)
    q = {"hub.mode": "subscribe", "hub.verify_token": "hook", "hub.challenge": "777"}
    assert hook.verify("meta", q) == (200, "777")
    assert hook.verify("meta", dict(q, **{"hub.verify_token": "x"}))[0] == 403
    assert hook.verify("meta", {"hub.mode": "nope"})[0] == 400
    assert hook.verify("meta", dict(q, **{"hub.challenge": "<script>"}))[0] == 400


def test_hook_routes_on_a_throwaway_app(box, monkeypatch):
    """The two route functions on a throwaway FastAPI app: a wrong secret is a 404, a lead is queued for
    Nova with the sales channel, a redelivery is dropped, Meta's GET check is answered."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from agents import store
    from inbound import hook
    monkeypatch.setenv("INBOUND_HOOK_SECRET", "hook-secret")
    c = TestClient(hook.mount(FastAPI()))
    raw = json.dumps({"name": "Jo Route", "phone": "8655550162", "address": "3 Example Ct"}).encode()
    assert c.post("/hooks/inbound/wrong/website", content=raw).status_code == 404
    assert c.post("/hooks/inbound/hook-secret/Not Plain", content=raw).status_code == 404
    got = c.post("/hooks/inbound/hook-secret/website", content=raw, headers={"content-type": "application/json"})
    assert got.status_code == 200 and got.json()["queued"] == 1
    t = store.task(got.json()["tasks"][0])
    assert (t["agent"], t["workflow"], t["source"], t["mode"], t["slack_channel"]) == (
        "inbound", "inbound_lead", "webhook:inbound", "direct", "CSALES")
    assert store.payload_of(t)["delivery"]["phone"] == "8655550162"
    assert c.post("/hooks/inbound/hook-secret/website", content=raw).json() == {"ok": True, "duplicate": True}
    assert c.post("/hooks/inbound/hook-secret/website", content=b"").status_code == 400
    v = c.get("/hooks/inbound/hook-secret/meta", params={"hub.mode": "subscribe", "hub.verify_token": "hook-secret",
                                                         "hub.challenge": "42"})
    assert v.status_code == 200 and v.text == "42"
    assert c.get("/hooks/inbound/wrong/meta").status_code == 404
    monkeypatch.delenv("INBOUND_HOOK_SECRET")
    assert c.post("/hooks/inbound/hook-secret/website", content=raw).status_code == 404


def test_hook_google_key_is_checked_and_dropped(box, monkeypatch):
    from agents import store
    from inbound import hook
    monkeypatch.setenv("INBOUND_HOOK_SECRET", "h")
    monkeypatch.setenv("INBOUND_GOOGLE_FORM_KEY", "gk")
    bad = json.dumps({"lead_id": "G1", "google_key": "x"}).encode()
    ok = json.dumps({"lead_id": "G2", "google_key": "gk", "user_column_data": [{"column_id": "FULL_NAME", "string_value": "Pat"}]}).encode()
    assert hook.receive("h", "google", {}, bad)[0] == 401
    st, body = hook.receive("h", "google", {}, ok)
    assert st == 200 and "google_key" not in store.payload_of(store.task(body["tasks"][0]))["delivery"]


# ---------------------------------------------------------------------- the intake
def test_intake_plan_writes_nothing_and_keeps_history(box, kinds):
    from agents.selftest_inbound_nova import PROFILE, FakeCRM
    from inbound import intake
    crm = FakeCRM()
    r = intake.handle({"name": "Pat Sample", "phone": "8655550142", "address": "1 Example St", "gclid": "C"}, "website",
                      live=False, crm=crm, profile=PROFILE, pol=_pol(), received=NOW)
    assert r["status"] == "planned" and r["detail"] == "google_ads" and not crm.writes
    assert any("create the record" in x for x in r["plan"])
    rows = intake.leads("2000-01-01T00:00:00Z")
    assert rows[-1]["channel"] == "google_ads" and rows[-1]["received_at"] == "2026-12-07T15:00:00Z"
    dup = intake.handle({"name": "Pat Sample", "phone": "865.555.0142"}, "website", live=False, crm=crm, profile=PROFILE, pol=_pol())
    assert dup["status"] == "duplicate" and dup["duplicate_of"] == r["lead_id"]


def test_a_death_in_their_words_is_an_inherited_house_whatever_ad_it_came_from(box, kinds):
    from agents.selftest_inbound_nova import PROFILE, FakeCRM
    from agents.workflows import inbound_lead
    from inbound import intake
    r = intake.handle({"name": "Robin Sample", "phone": "8655550145", "address": "7 Example St", "a": "repairs",
                       "message": "Not the owner. That was my mom's house, she passed away in May."}, "website",
                      live=False, crm=FakeCRM(), profile=PROFILE, pol=_pol(), received=NOW)
    assert r["avatar"] == "repairs" and r["seller_type"] == "inherited"
    assert "not_owner" not in r["quality"]["flags"]
    said = inbound_lead.render({}, r)
    assert "Seller type: Inherited house, from what they wrote about a death or an estate (the ad was Needs work)." in said
    plain = intake.handle({"name": "Lee Sample", "phone": "8655550146", "address": "8 Example St", "a": "repairs",
                           "message": "The roof leaks."}, "website", live=False, crm=FakeCRM(), profile=PROFILE, pol=_pol(),
                          received=NOW)
    assert plain["seller_type"] == "repairs" and "Seller type: Needs work." in inbound_lead.render({}, plain)


def test_intake_live_creates_or_attaches_and_keeps_what_a_person_set(box, kinds):
    from agents.selftest_inbound_nova import PROFILE, FakeCRM, _rec
    from inbound import intake
    crm = FakeCRM([_rec("r-1", "9 Example St", "37917", "o-1", "Lee", "Example", status="Warm Lead")])
    crm.values["r-1"] = {"Lead Source": "Mail"}
    r = intake.handle({"first_name": "Pat", "last_name": "Sample", "phone": "8655550142", "address": "2 Sample Rd",
                       "zip": "37917", "gclid": "C"}, "website", live=True, crm=crm, profile=PROFILE, pol=_pol())
    u = r["record_uuid"]
    assert r["status"] == "new lead" and ("status", u, "new_lead") in crm.writes and ("assign", u, "lm-1") in crm.writes
    assert ("tags", u, ("Inbound", "Inbound - Google Ads")) in crm.writes and ("lists", u, ("Inbound",)) in crm.writes
    e = intake.handle({"first_name": "Robin", "phone": "8655550143", "address": "9 Example Street", "zip": "37917"},
                      "website", live=True, crm=crm, profile=PROFILE, pol=_pol())
    assert e["record_uuid"] == "r-1" and e["status"] == "written"
    assert not any(w[0] == "status" and w[1] == "r-1" for w in crm.writes)
    assert crm.values["r-1"]["Lead Source"] == "Mail" and "Lead Source" in e["kept_fields"]
    assert crm.recs["r-1"]["owner"]["first_name"] == "Lee"


def test_intake_test_and_empty_deliveries(box):
    from agents.selftest_inbound_nova import FakeCRM
    from inbound import intake
    assert intake.handle({"first_name": "T", "phone": "8655550144", "is_test": "true"}, "google", live=True,
                         crm=FakeCRM())["status"] == "test"
    assert intake.handle({"utm_source": "google"}, "website", live=True, crm=FakeCRM())["status"] == "empty"
    assert intake.handle("not a dict", "website", live=True, crm=FakeCRM())["ok"] is False


def test_intake_meta_delivery_is_fetched_and_its_checkbox_kept(box, monkeypatch):
    """A Meta delivery is only the lead's id: the answers are fetched (Penn's client, injected here), the
    checkbox tick is kept, and with no consent words kept the lead is not textable."""
    from agents.selftest_inbound_nova import PROFILE
    from inbound import intake
    asked = []

    def fetch(lid):
        asked.append(lid)
        return {"id": lid, "created_time": "2026-12-07T14:58:00+0000", "field_data": [
            {"name": "full_name", "values": ["Pat Sample"]}, {"name": "phone_number", "values": ["+18655550145"]},
            {"name": "street_address", "values": ["4 Example Ave"]}],
            "custom_disclaimer_responses": [{"checkbox_key": "c1", "is_checked": "1"}]}

    monkeypatch.setattr(intake, "FETCH", fetch)
    r = intake.handle({"leadgen_id": "123", "page_id": "9"}, "meta", live=False, profile=PROFILE)
    assert asked == ["123"] and r["status"] == "planned" and r["detail"] == "meta"
    assert r["first_name"] == "Pat" and r["street"] == "4 Example Ave"
    assert r["can_text"] is False and "words" in r["consent_why"]

    def broken(lid):
        raise RuntimeError("the token has expired")

    monkeypatch.setattr(intake, "FETCH", broken)
    r = intake.handle({"leadgen_id": "124"}, "meta", live=False, profile=PROFILE)
    assert r["status"] == "unfetched" and r["leadgen_id"] == "124" and r["detail"] == "meta"
    assert "token has expired" in r["problem"] and r["lead_id"]
    from agents.workflows import inbound_lead
    said = inbound_lead.render({}, r)
    assert "124" in said and "leads center" in said and "nobody to call" not in said
    assert intake.leads("2000-01-01T00:00:00Z")[-1]["status"] == "unfetched"


# ---------------------------------------------------------------------- the landing page
GOOD = ("<html><head><title>Sell your house</title></head><body>"
        "<h1>Sell your Knox County house as-is, on the date you pick</h1>"
        "<p>We buy houses in Knoxville and Maryville. A cash offer in 3 steps.</p>"
        "<form><label for='a'>Property address</label><input id='a' name='address' required>"
        "<input name='first_name' required><input type='tel' name='phone' required><input type='hidden' name='gclid'>"
        "<p>By clicking you agree to receive calls and texts. Message and data rates may apply. Reply STOP to opt out.</p>"
        "<button>Get my offer</button></form>"
        "<p>No repairs, no cleaning, no showings, no agent commissions. We pay the usual closing costs and handle the "
        "paperwork. Close in as few as 7 days, or pick the closing date.</p>"
        "<p>We're investors, so we usually offer less than a listing might bring. Getting an offer costs nothing and "
        "you don't have to take it.</p>"
        "<blockquote>Kind and quick. Pat, Maryville</blockquote><blockquote>Easy. Lee S., Knoxville</blockquote>"
        "<p>Read our Google reviews.</p><a href='tel:8655550100'>Call</a>"
        "<footer>Sample Home Buyers. EQUAL HOUSING OPPORTUNITY.</footer></body></html>")


def test_landing_score_ships_a_good_page_and_fails_a_bad_one():
    from agents.selftest_inbound_nova import PROFILE
    from inbound import landing
    r = landing.score(GOOD, "https://www.example.com/sell", PROFILE,
                      pagespeed={"scores": {"performance": 90}, "field": {"LCP": {"verdict": "good"}}})
    assert not r["failed"] and r["total"] >= 85 and r["verdict"].startswith("ready to ship")
    assert sum(d["max"] for d in r["dimensions"]) == 100
    assert r["signals"]["address_first"] and r["signals"]["required_fields"] == 3 and r["signals"]["cta"] == "Get my offer"
    assert not r["compliance"], "the EHO line and a carrier keyword in the consent words never fail a page"
    bad = ("<html><body><h1>WE BUY HOUSES FAST!!</h1><p>Top dollar, guaranteed offer. Act now.</p>"
           "<form><input name=a><input name=b><input name=c><input name=d><input name=phone><input type=submit value=Submit>"
           "</form></body></html>")
    b = landing.score(bad, "", PROFILE)
    assert b["failed"] and b["fixes"][0].startswith("Voice and compliance: BLOCK")
    form = next(d for d in b["dimensions"] if d["key"] == "form")
    assert any("Get my offer" in f for f in form["fixes"]) and any("four required" in f for f in form["fixes"])


def test_landing_long_intro_paragraph_is_not_a_subhead():
    from inbound import landing
    long_p = " ".join(["word"] * 60)
    s = landing.signals("<h1>Sell your house</h1><p>%s</p>" % long_p)
    assert s["subhead"] == ""


def test_landing_brief_is_clean_and_plans_the_form():
    from agents.selftest_inbound_nova import PROFILE
    from inbound import compliance, landing, textrules
    b = landing.brief("sell an inherited house in Knox County", PROFILE)
    assert b["market"] == "Knox County" and b["blocks"] == [] and b["placeholders"] > 0
    assert [s["name"] for s in b["sections"]][:2] == ["Hero", "How it works"]
    assert b["form"]["fields"][0]["label"] == "Property address" and sum(f["required"] for f in b["form"]["fields"]) <= 4
    assert compliance.CONSENT.search(b["form"]["consent"]) and "gclid" in b["form"]["hidden"]
    assert all(h["words"] <= 14 for h in b["headlines"]) and any("probate" in q.lower() for q, _a in b["faq"])
    assert not any("foreclosure" in a.lower() for _q, a in b["faq"])
    md = landing.brief_markdown(b)
    assert not textrules.has_dash(md) and "application/ld+json" in md
    nb = landing.brief("sell a rental with tenants in Knox County", {})
    assert nb["market"] == "Knox County" and any("tenants" in q for q, _a in nb["faq"])


# ---------------------------------------------------------------------- the budget math
def test_budget_break_even_and_meta_floor():
    from agents.workflows import budget_plan
    p = budget_plan.make_plan(3000, {"average_fee": 12000}, {"total": {}, "channels": {}})
    r = p["rates"]
    assert (r["l2c_from"], r["c2c_from"]) == ("assumed", "assumed") and r["cpl"] == 168.0 and r["cpc"] == 8400.0
    meta = next(x for x in p["rows"] if x["bucket"].startswith("Meta"))
    assert meta["monthly"] == 0 and p["moved_from_meta"] > 0 and sum(x["monthly"] for x in p["rows"]) == 3000
    big = budget_plan.make_plan(20000, {"average_fee": 12000}, {"total": {}, "channels": {}})
    assert next(x for x in big["rows"] if x["bucket"].startswith("Meta"))["monthly"] > 0
    roll = {"total": {"leads": 40, "contract": 4, "closed": 2}, "channels": {
        "google_ads": {"leads": 30, "contract": 1, "closed": 0, "spend": 12000.0}}}
    hot = budget_plan.make_plan(20000, {"average_fee": 12000}, roll)
    g = next(x for x in hot["rows"] if x["bucket"].startswith("Google"))
    assert "cut or fix" in g["measured"] and g["share_pct"] < 55
    assert budget_plan.dollars("$3,000") == 3000 and budget_plan.dollars("2.5k") == 2500 and budget_plan.dollars("lots") == 0
    lines = budget_plan.plan_lines(p, {"target_cost_per_contract": 3000})
    assert lines[0].startswith("Break-even: $12,000 average fee") and any("makes money" in x for x in lines)
    assert not any(chr(0x2014) in x or chr(0x2013) in x for x in lines)


def test_period_days():
    from agents.autopilot import inbound_nova
    assert inbound_nova.period_days("", 7) == 7 and inbound_nova.period_days("30d", 7) == 30
    assert inbound_nova.period_days("2w", 7) == 14 and inbound_nova.period_days("3m", 7) == 90
    assert inbound_nova.period_days("forever", 90) == 90


# ---------------------------------------------------------------------- the two stages
def test_clock_alerts_once_without_the_phone(box, kinds):
    from agents.autopilot import activity, sweep
    from agents.selftest_inbound_nova import PROFILE, FakeCRM, _ev
    from inbound import intake
    crm = FakeCRM()
    pol = _pol()
    intake.handle({"first_name": "Avery", "phone": "8655550180", "address": "21 Example St", "zip": "37917", "gclid": "C"},
                  "website", live=False, crm=crm, profile=PROFILE, pol=pol, received=NOW - timedelta(minutes=30))
    intake.handle({"first_name": "Blake", "phone": "8655550181", "address": "22 Example St", "zip": "37917"}, "website",
                  live=False, crm=crm, profile=PROFILE, pol=pol, received=NOW - timedelta(minutes=30))
    activity._store([_ev(1, "2026-12-07 14:40:00", "owner.call.made", "o-x", "8655550181")])
    out = sweep.run("inbound_speed_to_lead", crm=crm, now=NOW, pol=pol)
    assert len(out.alerts) == 1 and "Avery at 21 Example St" in out.alerts[0] and "Google Ads" in out.alerts[0]
    assert not re.search(r"\d{3}\D?\d{3}\D?\d{4}", out.alerts[0])
    posts = sweep.posts({"id": 1, "workflow": "inbound_speed_to_lead", "source": "schedule"}, out.as_dict())
    assert [p["kind"] for p in posts] == ["pipeline"]
    assert not sweep.posts({"id": 2, "workflow": "inbound_speed_to_lead", "source": "schedule"}, out.as_dict())


def test_clock_defers_only_inside_the_account_clock_hours(box, kinds, monkeypatch):
    """The account's speed_to_lead pings New Leads 09:00-18:00 Mon-Fri; on a Saturday or an evening this clock
    alerts by itself instead of leaving the lead to a stage that is not running."""
    from agents import config
    from agents.autopilot import inbound_nova
    monkeypatch.setattr(config, "MODE", "live")
    pol = _pol("live")
    st = pol.stages["inbound_speed_to_lead"]
    monday_10am = NOW
    saturday_11am = datetime(2026, 12, 12, 16, 0, tzinfo=timezone.utc)
    monday_7pm = datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc)
    assert inbound_nova._defer(st, pol, monday_10am) == "speed_to_lead"
    assert inbound_nova._defer(st, pol, saturday_11am) == ""
    assert inbound_nova._defer(st, pol, monday_7pm) == ""
    assert inbound_nova._defer(st, _pol("plan"), monday_10am) == ""
    assert inbound_nova.runs_now(st, saturday_11am, pol.tz) is True     # its own window runs Mon-Sat 08:00-20:00


def test_site_health_reads_the_weekly_crawl():
    from agents.autopilot import inbound_nova
    one = {"day": "2026-12-07", "crawled": 1, "site": [], "issues": {"slow page": 1}, "broken": 0, "perf": 92,
           "field": {"LCP": "good"}}
    assert inbound_nova.health_line(one, {}) == ("Site health (crawl of 2026-12-07): 1 page crawled, 1 problem, "
                                                 "0 broken links, mobile performance 92 of 100.")
    assert inbound_nova.health_line({"day": "2026-12-07"}, {}) == ""


def test_report_lists_every_channel(box, kinds):
    from agents.autopilot import inbound_nova
    from agents.selftest_inbound_nova import PROFILE, FakeCRM
    from inbound import history, intake
    crm = FakeCRM()
    for i, payload in enumerate([{"first_name": "Gale", "phone": "8655550190", "gclid": "C"},
                                 {"first_name": "Hal", "phone": "8655550191", "referrer_domain": "yelp.com"}]):
        intake.handle(payload, "website", live=False, crm=crm, profile=PROFILE, pol=_pol(), received=NOW - timedelta(days=1, hours=i))
    history.snapshot("google_ads", "2026-12-05", {"spend": 300})
    rep = inbound_nova.build_report(7, now=NOW, crm=crm, pol=_pol(), profile=PROFILE)
    keys = {r["key"] for r in rep["rows"]}
    assert {"gbp_call", "gbp_web", "organic", "ai_referral", "bing_apple", "directory", "youtube_organic", "referral"} <= keys
    assert rep["leads"] == 2 and rep["spend"] == 300 and "Directory listing 1" in rep["lines"][0]
    assert any(x.startswith("Next:") for x in rep["lines"])


def test_block_problems():
    from agents.autopilot import inbound_nova, policy
    ok = policy.Stage("c", "inboundclock", "inbound", "plan", "", [], [], {"alert_minutes": 10, "hours": "08:00-20:00",
                                                                          "days": ["Mon", "Sat"], "covers": ["ibspeed"]})
    assert inbound_nova.block_problems(ok) == []
    bad = policy.Stage("c", "inboundclock", "inbound", "plan", "", [], [], {"alert_minuts": 5, "days": ["Funday"]})
    probs = inbound_nova.block_problems(bad)
    assert any("alert_minutes" in p for p in probs) and any("days must" in p for p in probs)
    rep = policy.Stage("r", "inboundreport", "inbound", "plan", "", [], [], {"spend_sources": ["google_ads"], "days": 400})
    probs = inbound_nova.block_problems(rep)
    assert any("spend_sources" in p for p in probs) and any("days must" in p for p in probs)


def test_files_hold_no_dash_or_backspace():
    files = ["src/inbound/intake.py", "src/inbound/hook.py", "src/inbound/landing.py",
             "src/agents/autopilot/inbound_nova.py", "src/agents/selftest_inbound_nova.py",
             "src/agents/workflows/inbound_lead.py", "src/agents/workflows/inbound_report.py",
             "src/agents/workflows/inbound_doctor.py", "src/agents/workflows/channel_roi.py",
             "src/agents/workflows/budget_plan.py", "src/agents/workflows/landing_brief.py", "tests/test_inbound_nova.py"]
    for f in files:
        raw = (ROOT / f).read_bytes()
        text = raw.decode("utf-8")
        assert chr(0x2014) not in text and chr(0x2013) not in text, f
        assert b"\x08" not in raw and b"\r\n" not in raw, f
