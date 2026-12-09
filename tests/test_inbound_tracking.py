"""The tracking layer: Google's Data Manager shapes, errors and request status (inbound.datamanager), the
conversion upload paths (inbound.gads), the bidding ladder and the stage values (inbound.bidding), the page
script, match keys, coverage and junk checks (inbound.tracking), Meta's website event and ad set budgets
(inbound.meta), the hook's client IP rule and the intake's tracking keys. Zero network: Data Manager and Meta
calls go to fake transports. Invented people, streets and numbers only (the 865-555-01xx range)."""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from inbound import bidding, datamanager, gads, meta, tracking  # noqa: E402

SRC = ROOT / "src"
GMAIL = "gmail" + ".com"        # built here so the public scan never reads a real address
GOOGLEMAIL = "googlemail" + ".com"
MINE = [SRC / "inbound" / n for n in ("datamanager.py", "bidding.py", "tracking.py", "gads.py", "meta.py",
                                      "googleapi.py", "intake.py", "hook.py", "history.py")] + \
       [ROOT / "deploy" / "inbound_google_connect.py", SRC / "agents" / "autopilot" / "inbound_ads.py",
        SRC / "agents" / "workflows" / "ad_conversion_now.py", SRC / "agents" / "workflows" / "ads_review.py",
        SRC / "agents" / "selftest_inbound_ads.py", SRC / "agents" / "selftest_inbound_tracking.py"]
WHEN = datetime(2026, 12, 1, 15, 4, 5, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    """No setting on this machine changes a default under test, and no real Data Manager client is used."""
    for k in ("META_LEAD_EVENT_SOURCE", "INBOUND_GOOGLE_UPLOAD"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(datamanager, "CLIENT", None)


def test_no_file_carries_a_backspace_a_dash_or_crlf():
    for f in MINE + [Path(__file__)]:
        raw = f.read_bytes()
        assert b"\x08" not in raw, f.name
        text = raw.decode("utf-8")
        assert chr(0x2014) not in text and chr(0x2013) not in text, f.name
        assert b"\r\n" not in raw, "%s has CRLF line endings" % f.name


def test_portable_modules_import_nothing_from_siftstack():
    for name in ("datamanager.py", "bidding.py", "tracking.py"):
        text = (SRC / "inbound" / name).read_text(encoding="utf-8")
        assert "import agents" not in text and "from agents" not in text and "model_registry" not in text, name


# ---------------------------------------------------------------------- Data Manager: the shapes
def test_email_and_phone_follow_googles_rules():
    assert datamanager.norm_email(" Pat.Sample+ads@" + GMAIL.upper() + " ") == "patsample@" + GMAIL
    assert datamanager.norm_email("p.a.t@" + GOOGLEMAIL) == "pat@" + GOOGLEMAIL
    assert datamanager.norm_email("Pat.Sample+x@Example.com") == "pat.sample+x@example.com"   # dots and + kept elsewhere
    for bad in ("not-an-email", "@example.com", "pat@localhost", "+x@" + GMAIL, ""):
        assert datamanager.norm_email(bad) == "", bad
    assert datamanager.norm_phone("(865) 555-0101") == "+18655550101"
    assert datamanager.norm_phone("1-865-555-0101") == "+18655550101"
    assert datamanager.norm_phone("+44 20 7946 0958") == "+442079460958"
    assert datamanager.norm_phone("555-0101") == "" and datamanager.norm_phone("") == ""
    assert datamanager.hash_hex("+18655550101") == hashlib.sha256(b"+18655550101").hexdigest()
    assert datamanager.hash_hex("") == ""


def test_an_event_carries_the_strongest_click_id_hashed_ids_and_only_a_known_consent():
    e = datamanager.event(transaction_id="sift-4-qualified", when=WHEN, value=900, gclid="gc-1", gbraid="gb-1",
                          email="Pat.Sample@" + GMAIL, phone="(865) 555-0101")
    assert e["adIdentifiers"] == {"gclid": "gc-1"} and e["transactionId"] == "sift-4-qualified"
    assert e["eventTimestamp"] == "2026-12-01T15:04:05+00:00" and e["eventSource"] == "WEB"
    assert e["conversionValue"] == 900.0 and e["currency"] == "USD" and "consent" not in e
    ids = {k: v for d in e["userData"]["userIdentifiers"] for k, v in d.items()}
    assert ids == {"emailAddress": hashlib.sha256(("patsample@" + GMAIL).encode()).hexdigest(),
                   "phoneNumber": hashlib.sha256(b"+18655550101").hexdigest()}
    e2 = datamanager.event(transaction_id="t", when="2026-12-01T10:04:05-05:00", gbraid="gb", consent="denied",
                           source="call")
    assert e2["adIdentifiers"] == {"gbraid": "gb"} and e2["eventTimestamp"] == "2026-12-01T15:04:05+00:00"
    assert e2["consent"] == {"adUserData": "CONSENT_DENIED"} and e2["eventSource"] == "PHONE"
    assert "conversionValue" not in e2 and "userData" not in e2
    kept = datamanager.event(transaction_id="t", when=WHEN, hashed_email="a" * 64)
    assert kept["userData"]["userIdentifiers"] == [{"emailAddress": "a" * 64}]
    plain = datamanager.event(transaction_id="t", when=WHEN, hashed_email="pat@example.com")
    assert "userData" not in plain                 # a "hashed" value that is plain text is never sent
    assert datamanager.event(transaction_id="t", when=WHEN, source="kiosk")["eventSource"] == "OTHER"
    assert datamanager.consent_block({"ad_user_data": "granted", "ad_personalization": "no"}) == {
        "adUserData": "CONSENT_GRANTED", "adPersonalization": "CONSENT_DENIED"}
    assert datamanager.consent_block("unknown") == {}
    with pytest.raises(datamanager.DataManagerError):
        datamanager.event(transaction_id="", when=WHEN)
    with pytest.raises(datamanager.DataManagerError):
        datamanager.event(transaction_id="t", when="yesterday")


def test_a_destination_names_the_account_the_action_and_the_manager():
    d = datamanager.destination("123-456-7890", "customers/1234567890/conversionActions/987", "111-222-3333")
    assert d == {"operatingAccount": {"accountType": "GOOGLE_ADS", "accountId": "1234567890"},
                 "productDestinationId": "987", "loginAccount": {"accountType": "GOOGLE_ADS", "accountId": "1112223333"}}
    assert "loginAccount" not in datamanager.destination("customers/1234567890", "987")
    with pytest.raises(datamanager.DataManagerError):
        datamanager.destination("12345", "987")
    with pytest.raises(datamanager.DataManagerError):
        datamanager.destination("1234567890", "")


# ---------------------------------------------------------------------- Data Manager: calls through a fake
class Resp:
    def __init__(self, status, body):
        self.status_code, self._b, self.text = status, body, json.dumps(body)

    def json(self):
        return self._b


class FakeGoogle:
    """Stands where inbound.googleapi.Google stands under datamanager.Client."""

    def __init__(self, routes=None, missing=None):
        self.routes, self.calls, self._missing = dict(routes or {}), [], list(missing or [])

    def missing(self):
        return list(self._missing)

    def request(self, method, url, headers=None, **kw):
        self.calls.append(dict(kw, method=method, url=url, headers=dict(headers or {})))
        for key, ans in self.routes.items():
            if url.endswith(key):
                return ans.pop(0) if isinstance(ans, list) else ans
        return Resp(404, {"error": {"code": 404, "message": "unknown path", "status": "NOT_FOUND"}})


def _ev(**kw):
    return datamanager.event(transaction_id=kw.pop("tid", "sift-4-qualified"), when=WHEN, **kw)


def test_ingest_sends_hex_encoding_and_validate_only_and_returns_the_request_id():
    g = FakeGoogle({"events:ingest": Resp(200, {"requestId": "req-9"})})
    c = datamanager.Client(google=g)
    dest = datamanager.destination("1234567890", "987")
    res = datamanager.ingest([_ev(gclid="gc", email="pat@example.com")], [dest], validate_only=True, client=c)
    call = g.calls[0]
    assert call["method"] == "POST" and call["url"] == datamanager.BASE + "/events:ingest"
    assert call["json"]["encoding"] == "HEX" and call["json"]["validateOnly"] is True
    assert call["json"]["destinations"] == [dest] and res == {"request_id": "req-9", "warnings": [], "sent": 1}
    datamanager.ingest([_ev(gclid="gc")], [dest], client=c)
    assert "encoding" not in g.calls[1]["json"]           # no user data, no encoding
    assert datamanager.ingest([], [dest], client=c)["sent"] == 0 and len(g.calls) == 2
    with pytest.raises(datamanager.DataManagerError):
        datamanager.ingest([_ev()] * (datamanager.MAX_EVENTS + 1), [dest], client=c)
    with pytest.raises(datamanager.DataManagerError):
        datamanager.ingest([_ev()], [dest] * (datamanager.MAX_DESTINATIONS + 1), client=c)
    with pytest.raises(datamanager.DataManagerError):
        datamanager.ingest([_ev()], [], client=c)
    off = datamanager.Client(google=FakeGoogle(missing=["INBOUND_GOOGLE_REFRESH_TOKEN"]))
    with pytest.raises(datamanager.DataManagerError) as e:
        datamanager.ingest([_ev()], [dest], client=off)
    assert "not connected" in str(e.value) and datamanager.CONNECT in str(e.value)


def test_a_refusal_is_said_in_plain_words_with_its_fix():
    disabled = {"error": {"code": 403, "message": "Data Manager API has not been used in project 1 before or it is disabled.",
                          "status": "PERMISSION_DENIED",
                          "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "SERVICE_DISABLED"}]}}
    c = datamanager.Client(google=FakeGoogle({"events:ingest": Resp(403, disabled)}))
    with pytest.raises(datamanager.DataManagerError) as e:
        datamanager.ingest([_ev(gclid="gc")], [datamanager.destination("1234567890", "987")], client=c)
    assert e.value.status == 403 and e.value.reason == "SERVICE_DISABLED" and e.value.fix == datamanager.ENABLE_FIX
    assert "not turned on" in str(e.value) and "Data Manager API, Enable" in str(e.value)
    scope = {"error": {"code": 403, "message": "Request had insufficient authentication scopes.",
                       "status": "PERMISSION_DENIED", "details": [{"reason": "ACCESS_TOKEN_SCOPE_INSUFFICIENT"}]}}
    lines = datamanager.explain(scope)
    assert lines and "does not carry the Data Manager permission" in lines[0] and "2026-12-07" in lines[0]
    assert datamanager.fix_for(datamanager.reason_of(scope)) == datamanager.SCOPE_FIX
    bad = {"error": {"code": 400, "message": "Invalid argument", "status": "INVALID_ARGUMENT", "details": [
        {"@type": "type.googleapis.com/google.rpc.BadRequest", "fieldViolations": [
            {"field": "events[0].eventTimestamp", "description": "must be in the past", "reason": "INVALID_TIMESTAMP"}]}]}}
    assert datamanager.explain(bad) == ["events[0].eventTimestamp: must be in the past (INVALID_TIMESTAMP)"]
    assert datamanager.explain({"error": {"code": 401, "status": "UNAUTHENTICATED", "message": "x"}})[0].startswith(
        "Google refused the sign-in")
    assert datamanager.explain({}) == []


def test_request_status_parses_each_destination_and_names_each_refusal():
    body = {"requestStatusPerDestination": [
        {"requestStatus": "PARTIAL_SUCCESS",
         "destination": {"operatingAccount": {"accountId": "1234567890"}, "productDestinationId": "987"},
         "eventsIngestionStatus": {"recordCount": "3"},
         "errorInfo": {"errorCounts": [
             {"reason": "PROCESSING_ERROR_REASON_INVALID_GCLID", "recordCount": "1", "recordIndices": ["2"]},
             {"reason": "PROCESSING_ERROR_REASON_INTERNAL_ERROR", "recordCount": 1, "recordIndices": [0]}]}}]}
    st = datamanager.parse_status(body)
    assert st["status"] == "PARTIAL_SUCCESS"
    row = st["per_destination"][0]
    assert row["action"] == "987" and row["account"] == "1234567890" and row["records"] == 3
    e0, e1 = st["errors"]
    assert e0["short"] == "INVALID_GCLID" and e0["indexes"] == [2] and e0["retry"] is False
    assert e0["why"] == datamanager.REASONS["INVALID_GCLID"] and e1["retry"] is True
    assert datamanager.status_lines(st) == ["1 conversion refused: %s" % datamanager.REASONS["INVALID_GCLID"],
                                            "1 conversion refused: %s" % datamanager.REASONS["INTERNAL_ERROR"]]
    assert datamanager.parse_status({})["status"] == "UNKNOWN"

    def overall(*sts):
        return datamanager.parse_status({"requestStatusPerDestination": [{"requestStatus": s} for s in sts]})["status"]

    assert overall("PROCESSING", "SUCCESS") == "PROCESSING" and overall("SUCCESS", "REQUEST_STATUS_SUCCESS") == "SUCCESS"
    assert overall("FAILED", "FAILED") == "FAILED" and overall("FAILED", "SUCCESS") == "PARTIAL_SUCCESS"
    assert datamanager.plain_reason("PROCESSING_ERROR_REASON_SOMETHING_NEW") == "something new"
    assert datamanager.retryable("PROCESSING_ERROR_REASON_TOO_RECENT_CLICK")
    g = FakeGoogle({"requestStatus:retrieve": Resp(200, body)})
    got = datamanager.request_status("req-9", client=datamanager.Client(google=g))
    assert got["status"] == "PARTIAL_SUCCESS" and g.calls[0]["params"] == {"requestId": "req-9"}
    assert g.calls[0]["method"] == "GET"
    with pytest.raises(datamanager.DataManagerError):
        datamanager.request_status("", client=datamanager.Client(google=g))


# ---------------------------------------------------------------------- the two upload paths
class NoTokenAds:
    """A Google Ads client with an account id and the sign-in but no developer token."""
    customer, login = "1234567890", ""

    def missing(self):
        return ["GOOGLE_ADS_DEVELOPER_TOKEN"]

    def ready(self):
        return False


def _item(action, order, **kw):
    it = {"customer_id": "1234567890", "login_customer_id": "", "conversion_action": "customers/1234567890/conversionActions/%s" % action,
          "order_id": order, "when": WHEN.isoformat(), "value": 900, "currency": "USD", "gclid": "gc-1",
          "hashed_email": hashlib.sha256(b"pat@example.com").hexdigest(), "hashed_phone": "", "source": "WEB",
          "consent": "unknown"}
    it.update(kw)
    return it


def test_conversions_go_through_data_manager_by_default_one_request_per_action(monkeypatch):
    assert gads.upload_mode("") == "data_manager" and gads.upload_mode("Data-Manager") == "data_manager"
    assert gads.upload_mode("carrier pigeon") == "data_manager" and gads.upload_mode("ads_api") == "ads_api"
    monkeypatch.setenv("INBOUND_GOOGLE_UPLOAD", "ads_api")
    assert gads.upload_mode("") == "ads_api" and gads.upload_mode("data_manager") == "data_manager"
    monkeypatch.delenv("INBOUND_GOOGLE_UPLOAD")
    g = FakeGoogle({"events:ingest": [Resp(200, {"requestId": "req-1"}), Resp(200, {"requestId": "req-2"})]})
    dm = datamanager.Client(google=g)
    ads = NoTokenAds()
    assert gads.upload_missing(ads, "data_manager", dm=dm) == []              # no developer token needed
    assert gads.upload_missing(ads, "ads_api") == ["GOOGLE_ADS_DEVELOPER_TOKEN"]
    items = [_item("100", "sift-4-qualified"), _item("111", "sift-4-appointment", consent="granted", source="PHONE"),
             _item("100", "sift-5-qualified", gclid="gc-2")]
    res = gads.upload_conversions(items, ads=ads, dm=dm)
    assert res["mode"] == "data_manager" and res["accepted"] == 3 and res["rejected"] == [] and res["request_id"] == "req-1"
    assert [r["action"] for r in res["requests"]] == ["100", "111"] and res["requests"][0]["indexes"] == [0, 2]
    first, second = g.calls[0]["json"], g.calls[1]["json"]
    assert first["destinations"][0]["productDestinationId"] == "100" and len(first["events"]) == 2
    assert [e["transactionId"] for e in first["events"]] == ["sift-4-qualified", "sift-5-qualified"]
    assert all("consent" not in e for e in first["events"])                  # unknown is left out, never granted
    assert second["events"][0]["consent"] == {"adUserData": "CONSENT_GRANTED"}
    assert second["events"][0]["eventSource"] == "PHONE" and first["encoding"] == "HEX"


def test_a_refused_action_is_reported_on_its_own_items_and_the_others_still_go():
    disabled = {"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "x",
                          "details": [{"reason": "SERVICE_DISABLED"}]}}
    g = FakeGoogle({"events:ingest": [Resp(200, {"requestId": "req-1"}), Resp(403, disabled)]})
    res = gads.upload_conversions([_item("100", "a"), _item("111", "b")], ads=NoTokenAds(), dm=datamanager.Client(google=g))
    assert res["accepted"] == 1 and [r["index"] for r in res["rejected"]] == [1]
    assert res["reason"] == "SERVICE_DISABLED" and "not turned on" in res["error"]
    assert any("not turned on" in line for line in res["lines"])


# ---------------------------------------------------------------------- bidding
def test_stage_values_at_a_15000_fee():
    assert bidding.stage_values(15000) == {"qualified": 900.0, "appointment": 2700.0, "offer": 4500.0,
                                           "contract": 11250.0, "closed": 15000.0}
    assert bidding.stage_values(0) == {} and bidding.stage_values("") == {}
    assert bidding.stage_values(15000, {"qualified": 0.1})["qualified"] == 1500.0
    assert bidding.stage_values(15000, {"qualified": 2, "offer": 0})["qualified"] == 900.0    # bad overrides ignored


@pytest.mark.parametrize("counts, step", [
    ({"conversions_30d": 14}, 1), ({"conversions_30d": 15}, 2), ({"conversions_30d": 29}, 2),
    ({"conversions_30d": 30}, 3), ({"conversions_30d": 30, "qualified_30d": 29}, 3),
    ({"conversions_30d": 30, "qualified_30d": 30}, 4), ({"conversions_30d": 40, "qualified_30d": 30, "value_30d": 14}, 4),
    ({"conversions_30d": 40, "qualified_30d": 30, "value_30d": 15}, 5), ({"conversions_30d": 40, "value_30d": 99}, 3),
])
def test_the_google_step_follows_each_boundary(counts, step):
    assert bidding.google_step(counts)["step"] == step


def test_the_google_step_says_the_target_and_what_unlocks_the_next():
    g = bidding.google_step({"conversions_30d": 31, "cpa_30d": 142.4})
    assert g["strategy"] == "Target cost per lead at $142 (the 30-day actual)" and g["rule"] == bidding.TARGET_MOVE
    one = bidding.google_step({"conversions_30d": 3})
    assert one["unlock"] == "15 conversions in 30 days (3 so far)" and one["rule"] == ""
    assert bidding.google_line({"conversions_30d": 3}).startswith("Google bidding: step 1 of 5, Maximize clicks")
    assert "step 5 of 5" in bidding.google_line({"conversions_30d": 40, "qualified_30d": 31, "value_30d": 20})


def test_the_meta_goal_needs_the_instant_form_and_about_200_leads():
    assert bidding.meta_goal({"leads_30d": 250, "instant_form": True})["goal"].startswith("Conversion leads")
    low = bidding.meta_goal({"leads_30d": 199, "instant_form": True})
    assert low["goal"] == "Leads" and "about 200 leads a month" in low["unlock"]
    site = bidding.meta_goal({"leads_30d": 500, "instant_form": False})
    assert site["goal"] == "Leads" and site["unlock"].startswith("Meta's instant form")
    assert bidding.meta_line({"leads_30d": 250, "instant_form": True}).startswith("Meta goal: Conversion leads")
    assert bidding.meta_line({"leads_30d": 500}).startswith("Meta goal: Leads. Conversion leads needs Meta's instant form")


# ---------------------------------------------------------------------- tracking: the page script
def test_the_page_script_keeps_the_click_and_sends_no_browser_lead_by_default():
    js = tracking.capture_snippet()
    assert js.startswith("<script>") and js.endswith("</script>")
    assert "localStorage" in js and "sift_attr" in js and '"fb.1." +' in js and "_fbp" in js and "_gcl_aw" in js
    for f in tracking.HIDDEN_FIELDS:
        assert '"%s"' % f in js, f
    assert 'el.type = "hidden"' in js and 'addEventListener("submit"' in js and "newEventId" in js
    assert "fbq" not in js and "gtag" not in js and "__SIFT_" not in js and chr(92) not in js
    both = tracking.capture_snippet(pixel_id="5550100123", google_tag_id="AW-1234567")
    assert 'fbq("init", PIXEL)' in both and '"PageView"' in both and '"Lead"' not in both
    assert '"user_data"' in both and "phone_number" in both and 'var GTAG = "AW-1234567";' in both
    lead = tracking.capture_snippet(pixel_id="5550100123", browser_lead=True)
    assert '"Lead"' in lead and "eventID" in lead
    junk = tracking.capture_snippet(pixel_id="<script>", google_tag_id="evil", cookie_days=9999)
    assert "fbq" not in junk and "gtag" not in junk and "var DAYS = 395;" in junk


# ---------------------------------------------------------------------- tracking: keys and coverage
def test_match_keys_name_what_each_platform_can_use_and_never_a_value():
    body = {"email": "pat@example.com", "phone": "8655550101", "first_name": "Pat", "city": "Knoxville",
            "record_uuid": "r1", "consent": {"ad_user_data": "granted"},
            "attribution": {"gclid": "gc", "fbclid": "fb", "fbp": "fb.1.1.2", "client_user_agent": "UA/1",
                            "client_ip": "8.8.8.8"}}
    mk = tracking.match_keys(body)
    assert mk["google"] == ["gclid", "email", "phone"] and mk["consent"] == "granted"
    assert mk["meta"] == ["fbc", "fbp", "email", "phone", "name", "location", "external_id", "user_agent", "ip"]
    assert "pat@example.com" not in json.dumps(mk) and "8.8.8.8" not in json.dumps(mk)
    assert "lead_id" in tracking.match_keys({"source_form": "meta_lead_ad", "external_id": "1234567890123456"})["meta"]
    assert tracking.ad_consent({"consent": {"given": True, "text": "I agree to calls and texts"}}) == "unknown"
    assert tracking.ad_consent({"consent": {"ad_user_data": "no"}}) == "denied"
    assert tracking.ad_consent({"attribution": {"ad_user_data": "accepted"}}) == "granted"


def test_coverage_counts_each_key_by_channel():
    bodies = [{"channel": "google_ads", "email": "a@example.com", "attribution": {"gclid": "g1"}},
              {"channel": "google_ads", "phone": "8655550102", "attribution": {}},
              {"channel": "meta", "source_form": "meta_lead_ad", "external_id": "1234567890123456"},
              {"channel": "meta", "attribution": {"fbc": "fb.1.1.x"}},
              {"channel": "seo", "consent": {"ad_user_data": "granted"}}]
    cov = tracking.coverage(bodies)
    g, m = cov["by_channel"]["google_ads"], cov["by_channel"]["meta"]
    assert cov["leads"] == 5 and g["leads"] == 2 and g["click_id"] == 0.5 and g["email"] == 0.5 and g["phone"] == 0.5
    assert m["leads"] == 2 and m["lead_id"] == 0.5 and m["fbc"] == 0.5 and m["email_or_phone"] == 0.0
    assert cov["consent"]["unknown"] == 0.8 and cov["google"]["email"] == 0.2
    line = tracking.coverage_line(cov)
    assert "Google Ads leads with a click id 50% of 2" in line and "Meta leads with a lead id or fbc 50% of 2" in line
    assert "ad consent recorded on 20%" in line and line.startswith("Match keys over 30 days (5 leads)")
    assert tracking.coverage_line(tracking.coverage([])) == "Match keys: no leads in the last 30 days to check."


# ---------------------------------------------------------------------- tracking: the junk checks
AREA = {"service_area": {"state": "TN", "counties": ["Knox", "Blount"]}}
LIVE = {"service_area": {"state": "TN", "counties": ["Knox", "Blount"]}, "business": {"production": True}}


def _base(**kw):
    b = {"first_name": "Pat", "last_name": "Sample", "phone": "8655550101", "street": "12 Example St", "zip": "37917",
         "state": "TN", "received_at": "2026-12-01T15:00:00Z", "answers": {"county": "Knox"}, "key": "k1"}
    b.update(kw)
    return b


def test_a_clean_lead_has_no_flag():
    assert tracking.junk_flags(_base(), AREA, []) == []
    q = tracking.quality(_base(), AREA, [], now=WHEN)
    assert q == {"junk": False, "flags": [], "checked_at": "2026-12-01T15:04:05Z"}
    assert tracking.junk_words([]) == "clean"


def test_a_repeat_in_30_days_is_a_duplicate():
    earlier = {"body": _base(received_at="2026-11-20T15:00:00Z", key="k0"), "status": "created"}
    assert tracking.junk_flags(_base(), AREA, [earlier]) == ["duplicate"]
    old = {"body": _base(received_at="2026-10-20T15:00:00Z", key="k0"), "status": "created"}
    assert tracking.junk_flags(_base(), AREA, [old]) == []
    test = {"body": _base(received_at="2026-11-20T15:00:00Z", key="k0"), "status": "test"}
    assert tracking.junk_flags(_base(), AREA, [test]) == []
    street = {"body": _base(received_at="2026-11-20T15:00:00Z", key="k0", phone="8655550199",
                            street="12 example street"), "status": "created"}
    assert tracking.junk_flags(_base(), AREA, [street]) == ["duplicate"]
    other_zip = {"body": _base(received_at="2026-11-20T15:00:00Z", key="k0", phone="8655550199", zip="37920"),
                 "status": "created"}
    assert tracking.junk_flags(_base(), AREA, [other_zip]) == []
    me = _base()
    assert tracking.junk_flags(me, AREA, [{"body": me, "status": "created"}]) == []     # the same lead read back


def test_outside_the_service_area():
    assert tracking.junk_flags(_base(answers={"county": "Somewhere else"}), AREA, []) == ["out_of_area"]
    assert tracking.junk_flags(_base(answers={"county": "Sevier County"}), AREA, []) == ["out_of_area"]
    assert tracking.junk_flags(_base(state="GA"), AREA, []) == ["out_of_area"]
    zips = {"service_area": {"zips": ["37917"]}}
    assert tracking.junk_flags(_base(zip="37920", answers={}), zips, []) == ["out_of_area"]
    cities = {"service_area": {"cities": ["Knoxville"]}}
    assert tracking.junk_flags(_base(city="Atlanta", answers={}), cities, []) == ["out_of_area"]
    assert tracking.junk_flags(_base(city="Atlanta"), AREA, []) == []      # cities count only when nothing else is named


def test_a_phone_that_cannot_be_dialed():
    for bad in ("555-0101", "(865) 155-0101", "0655550101", "5555555555", "8651110101"):
        assert tracking.junk_flags(_base(phone_given=bad), AREA, []) == ["bad_phone"], bad
    assert tracking.junk_flags(_base(phone="", phone_given=""), AREA, []) == []
    assert tracking.phone_ok("8655550101") and tracking.fictional_phone("8655550101")
    # A number that counts straight up or down (built here: written out it reads to the public scan as a phone).
    for start, step in ((2, 1), (9, -1), (5, 1), (8, -1)):
        run = "".join(str((start + i * step) % 10) for i in range(10))
        assert not tracking.phone_ok(run), run
        assert tracking.junk_flags(_base(phone_given=run), AREA, []) == ["bad_phone"], run


def test_not_the_owner_and_listed_with_an_agent():
    assert tracking.junk_flags(_base(answers={"county": "Knox", "owner": "No"}), AREA, []) == ["not_owner"]
    assert tracking.junk_flags(_base(message="I'm not the owner, I just rent it"), AREA, []) == ["not_owner"]
    # Selling for family is never "not the owner": a parent's house, an estate, a power of attorney.
    assert tracking.junk_flags(_base(message="I'm not the owner, it is my mom's"), AREA, []) == []
    assert tracking.junk_flags(_base(message="Not the owner, my dad passed away and I'm the executor"), AREA, []) == []
    assert tracking.junk_flags(_base(answers={"county": "Knox", "owner": "No, it was my mother's"}), AREA, []) == []
    assert tracking.junk_flags(_base(message="I am not the owner, I have power of attorney"), AREA, []) == []
    assert tracking.junk_flags(_base(answers={"county": "Knox", "owner": "Yes"}), AREA, []) == []
    assert tracking.junk_flags(_base(message="It is listed with an agent right now"), AREA, []) == ["listed_with_agent"]
    assert tracking.junk_flags(_base(situation="My realtor said to call you"), AREA, []) == ["listed_with_agent"]
    assert tracking.junk_flags(_base(message="We don't want a realtor"), AREA, []) == []
    assert tracking.junk_flags(_base(message="no realtor fees please"), AREA, []) == []


def test_a_test_or_a_bot():
    assert tracking.junk_flags(_base(first_name="Test"), AREA, []) == ["test_or_bot"]
    assert tracking.junk_flags(_base(first_name="Visit www.spam.example"), AREA, []) == ["test_or_bot"]
    assert tracking.junk_flags(_base(message="see https://a.example and https://b.example"), AREA, []) == ["test_or_bot"]
    assert tracking.junk_flags(_base(), LIVE, []) == ["test_or_bot"]        # a 555-01xx number in production
    assert tracking.junk_flags(_base(), AREA, []) == []                     # the same number on a test install
    assert tracking.junk_flags(_base(email="test@example.com", phone=""), LIVE, []) == ["test_or_bot"]
    words = tracking.junk_words(["duplicate", "bad_phone"])
    assert words == "a repeat of a lead in the last 30 days; the phone number is not a real number"


# ---------------------------------------------------------------------- Meta: website events and budgets
class MResp(Resp):
    pass


class FakeSession:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def request(self, method, url, params=None, data=None, headers=None, timeout=None):
        self.calls.append({"method": method, "url": url, "params": dict(params or {}), "data": data})
        for key, ans in self.routes.items():
            if key in url:
                if isinstance(ans, list):
                    return ans.pop(0)
                return ans(params, data) if callable(ans) else ans
        return MResp(404, {"error": {"message": "unknown path", "code": 803}})


def test_meta_user_data_hashes_the_new_keys_and_keeps_meta_cookies_raw():
    u = meta.user_data(email="Pat@Example.com", city="Knox ville", state="Tennessee", zip="37917-1234", country="US",
                       external_id="Rec-1", fbc="fb.1.1.x", fbp="fb.1.1.y")
    h = lambda s: hashlib.sha256(s.encode()).hexdigest()   # noqa: E731
    assert u["ct"] == [h("knoxville")] and u["zp"] == [h("37917")] and u["country"] == [h("us")]
    assert u["external_id"] == [h("rec-1")] and u["fbc"] == "fb.1.1.x" and u["fbp"] == "fb.1.1.y"
    assert "st" not in u and "lead_id" not in u          # a state spelled out is left out rather than sent wrong
    assert meta.user_data(state="TN")["st"] == [h("tn")]


def test_a_website_event_carries_the_page_its_id_and_the_browser():
    ev = meta.website_event("Lead", WHEN, {"em": ["x"]}, event_id="ev.1.a", event_source_url="https://www.example.com/sell",
                            client_ip="8.8.8.8", client_user_agent="UA/1")
    assert ev["action_source"] == "website" and ev["event_id"] == "ev.1.a" and ev["event_time"] == int(WHEN.timestamp())
    assert ev["user_data"]["client_ip_address"] == "8.8.8.8" and ev["user_data"]["client_user_agent"] == "UA/1"
    assert ev["event_source_url"] == "https://www.example.com/sell" and "custom_data" not in ev
    assert meta.crm_event("Qualified Lead", WHEN, {}, event_id="e")["custom_data"]["lead_event_source"] == "SiftStack"


def test_meta_lead_event_source_is_a_setting(monkeypatch):
    monkeypatch.setenv("META_LEAD_EVENT_SOURCE", "Sample CRM")
    assert meta.crm_event("Qualified Lead", WHEN, {}, event_id="e")["custom_data"]["lead_event_source"] == "Sample CRM"


def test_an_ad_set_budget_is_set_in_cents_and_read_back():
    state = {"daily_budget": "5000", "status": "ACTIVE"}

    def adset(params, data):
        if data:
            state.update({k: str(v) for k, v in data.items()})
            return MResp(200, {"success": True})
        return MResp(200, dict(state, id="120200000000002", name="AS06 Example", effective_status=state["status"],
                               updated_time="2026-12-01T10:00:00-0500"))

    g = meta.Graph("tok-1", session=FakeSession({"120200000000002": adset}))
    got = meta.get_adset("120200000000002", graph=g)
    assert got["daily"] == 50.0 and got["status"] == "ACTIVE" and got["updated_time"].startswith("2026-12-01")
    after = meta.set_adset_budget("120200000000002", 100, graph=g)
    post = [c for c in g.http.calls if c["method"] == "POST"][0]
    assert post["data"]["daily_budget"] == 10000 and after["daily"] == 100.0
    paused = meta.set_adset_budget("120200000000002", 0, graph=g)
    assert paused["status"] == "PAUSED"
    with pytest.raises(meta.MetaError):
        meta.get_adset("", graph=g)


# ---------------------------------------------------------------------- the hook and the intake
def test_the_hook_takes_the_ip_from_the_request_and_never_a_private_one():
    from inbound import hook
    assert hook.client_ip({"Fly-Client-IP": "8.8.8.8"}) == "8.8.8.8"
    assert hook.client_ip({"x-forwarded-for": "9.9.9.9, 8.8.4.4"}) == "8.8.4.4"     # the proxy's own entry, last
    for bad in ("10.0.0.5", "127.0.0.1", "192.168.1.2", "not an ip", ""):
        assert hook.client_ip({"fly-client-ip": bad}) == "", bad


def test_intake_keeps_the_tracking_keys_the_answers_and_the_phone_as_given():
    from inbound import intake
    payload = {"first_name": "Pat", "phone": "555-0101", "fbclid": "fb-1", "fbp": "fb.1.1.2", "a": "inherited",
               "event_id": "ev.1.x", "client_user_agent": "UA/1", "client_ip": "8.8.8.8", "county": "Somewhere else",
               "owner": "No"}
    lead = {"received_at": "2026-12-01T15:00:00Z", "attribution": {"fbclid": "fb-1"}}
    intake._extras(payload, lead)
    a = lead["attribution"]
    assert a["fbp"] == "fb.1.1.2" and a["a"] == "inherited" and a["event_id"] == "ev.1.x"
    assert a["client_user_agent"] == "UA/1" and a["client_ip"] == "8.8.8.8"
    ms = int(datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc).timestamp() * 1000)
    assert a["fbc"] == "fb.1.%d.fb-1" % ms
    assert lead["answers"] == {"county": "Somewhere else", "owner": "No"} and lead["phone_given"] == "555-0101"
    flags = tracking.junk_flags(dict(lead, phone="5550101"), AREA, [])
    assert flags == ["out_of_area", "bad_phone", "not_owner"]
    other = {"attribution": {}}
    intake._extras({"client_ip": "not-an-ip; drop table"}, other)
    assert "client_ip" not in other["attribution"]


def test_the_note_says_the_seller_type_and_the_junk_check_and_never_the_ip_or_the_browser():
    from inbound import intake, leadform
    lead = leadform.normalize({"name": "Pat Sample", "phone": "8655550142", "address": "1 Example St",
                               "landing_url": "https://www.example.com/sell"}, "website")
    lead["attribution"].update(client_ip="8.8.8.8", client_user_agent="UA/1")
    lead.update(channel_detail="website", channel_label="Website", evidence="the site form", avatar="general",
                quality={"junk": True, "flags": ["out_of_area"], "checked_at": "2026-12-01T15:00:00Z"})
    note = intake.note_text(lead, 7)
    assert "Seller type: " in note and "Junk check: outside the service area." in note
    assert "8.8.8.8" not in note and "UA/1" not in note
    assert chr(0x2014) not in note and chr(0x2013) not in note


def test_a_death_in_their_words_makes_the_seller_type_inherited_whatever_ad_it_came_from():
    from inbound import intake, leadform
    lead = leadform.normalize({"name": "Pat Sample", "phone": "8655550142", "address": "1 Example St",
                               "message": "Not the owner. That was my mom's house, she passed away in May."}, "website")
    lead.update(channel_detail="meta", channel_label="Meta", evidence="the ad's utm tags", avatar="repairs")
    assert intake._seller_type(lead) == "inherited"
    lead["seller_type"] = intake._seller_type(lead)
    lead["quality"] = tracking.quality(lead, AREA, [])
    assert "not_owner" not in lead["quality"]["flags"]
    note = intake.note_text(lead, 8)
    assert "Seller type: Inherited house (their own words are about a death or an estate; the ad was Needs work)." in note
    plain = dict(lead, message="The roof leaks.", avatar="repairs")
    plain["seller_type"] = intake._seller_type(plain)
    assert plain["seller_type"] == "repairs" and "Seller type: Needs work." in intake.note_text(plain, 9)
    form = dict(lead, message="", answers={"owner": "I'm handling it for family or an estate"}, avatar="general")
    assert intake._seller_type(form) == "inherited"


def test_the_family_check_works_without_the_avatars_module(monkeypatch):
    """The attribution skill carries tracking.py without avatars.py: its own list must still see a death."""
    phrases = ["that was my mom's, she passed away", "I'm the executor", "my husband died in March",
               "the house is in probate", "we are the heirs", "my late father's house", "it was my parents' home",
               "I have power of attorney for my dad", "the estate is selling it"]
    for text in phrases:
        assert tracking._ON_BEHALF.search(text), text
    assert not tracking._ON_BEHALF.search("just curious what it's worth")
    assert not tracking._ON_BEHALF.search("I'm a real estate agent")
    import builtins
    real_import = builtins.__import__

    def no_avatars(name, globals=None, locals=None, fromlist=(), level=0):
        if level and fromlist and "avatars" in fromlist:
            raise ImportError("no avatars module in this skill")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", no_avatars)
    for text in phrases:
        assert tracking.on_behalf_of_family(text), text
    assert not tracking.on_behalf_of_family("I'm not the owner, I just rent it")
