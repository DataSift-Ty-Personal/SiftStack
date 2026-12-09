"""Tracking for Penn's paid ads: the conversions back to Google (the Data Manager API by default, the Google Ads
API on request) and to Meta (CRM events and the server-side Lead), the request checks that say what Google did
with each upload, auto release, the quarter-hourly stage reading the account log, the DataSift webhook
workflow, intake's Meta Lead, and the Meta micro setups judged on qualified leads with their budget release.

Zero network: the fakes and the harness of selftest_inbound_ads (Google Ads, Data Manager, Meta, the log copy,
the CRM). The releases are given the time they run at, so the fixed clock of the section holds throughout.
Invented people, streets and numbers only (the 865-555-01xx range).
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import config
from .selftest_autopilot import EMPLOYEES
from .selftest_inbound_ads import MICRO_A, MICRO_B, NOW, FakeCRM, _no_dash, harness, playbook, task

LEAD_AD = "1200000000009001"            # a Meta lead ad's own id reads 15 to 17 digits
PUBLIC_IP = "8.8.8.8"                   # a public resolver's address, never a person's
UA = "Mozilla/5.0 (Example test browser)"
DISABLED = {"error": {"code": 403, "status": "PERMISSION_DENIED",
                      "message": "Data Manager API has not been used in project 555 before or it is disabled.",
                      "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "SERVICE_DISABLED"}]}}


def _stamp(w) -> str:
    return w.strftime("%Y-%m-%dT%H:%M:%SZ")


def _lead(i: int, channel: str, record: str, attr: dict | None = None, **body) -> int:
    from inbound import history
    body.setdefault("received_at", _stamp(NOW - timedelta(days=4)))
    body.setdefault("source_form", "website")
    body.setdefault("key", "p:86555501%02d" % i)
    body["attribution"] = attr or {}
    return history.add_lead(body, channel, "test", "created", record)


def _sweep(stage: str, env: dict, pol, now=None):
    from .autopilot import sweep
    return sweep.run(stage, crm=env["crm"], now=now or NOW, pol=pol, sources={}, scorer=object())


def run(check, tmp: Path) -> None:
    with harness(tmp, "inbound_tracking") as example:
        from inbound import datamanager, gads, meta
        from .autopilot import inbound_ads as ia, policy
        crm = FakeCRM({})
        ia.CRM = crm
        env = {"crm": crm, "google": datamanager.CLIENT.google, "graph": meta.CLIENT, "ads": gads.CLIENT, "log": ia.LOG,
               "profile": example, "plan": policy.parse(playbook("plan"), EMPLOYEES),
               "live": policy.parse(playbook("live"), EMPLOYEES),
               "auto": policy.parse(playbook("live", auto_release=True), EMPLOYEES),
               "api": policy.parse(playbook("live", google_upload="ads_api"), EMPLOYEES)}
        for part in (_conversions, _auto, _fast, _webhook, _lead_event, _micro):
            ia.POLICY = env["live"]
            try:
                part(check, env)
            finally:
                config.MODE = "dry"


# ---------------------------------------------------------------------- the daily conversions and their release
def _conversions(check, env: dict) -> None:
    from inbound import history
    from . import release
    from .autopilot import inbound_ads as ia, ledger
    crm, google, graph, ads, log = env["crm"], env["google"], env["graph"], env["ads"], env["log"]

    l_g = _lead(10, "google_ads", "rec-g", {"gclid": "gc-10"}, email="pat@example.com", phone="8655550110")
    l_m = _lead(11, "meta", "rec-m", {"fbclid": "fb-11"}, source_form="meta_lead_ad", external_id=LEAD_AD,
                email="lee@example.com", phone="8655550111", first_name="Lee", last_name="Sample", city="Knoxville",
                state="TN", zip="37917")
    _lead(12, "google_ads", "rec-d", {"gclid": "gc-12"}, consent={"ad_user_data": "denied"})
    _lead(13, "google_ads", "rec-s", {"gclid": "gc-13"})
    _lead(14, "seo", "rec-o", {})
    l_w = _lead(15, "meta", "rec-w", {"fbclid": "fb-15", "fbp": "fb.1.1763300000000.5550115",
                                      "landing_url": "https://www.example.com/sell?a=inherited", "client_user_agent": UA,
                                      "client_ip": PUBLIC_IP, "event_id": "ev.1763300000000.abc"},
                received_at=_stamp(NOW - timedelta(days=1)), email="kim@example.com", phone="8655550115",
                quality={"junk": False, "flags": [], "checked_at": _stamp(NOW - timedelta(days=1))})
    crm.statuses.update({"rec-g": "under_contract", "rec-m": "closed", "rec-d": "closed", "rec-s": "sold",
                         "rec-o": "closed", "rec-w": "new_lead"})
    log.add("rec-g", "under_contract", NOW - timedelta(days=2))
    log.add("rec-m", "closed", NOW - timedelta(days=1))

    out = _sweep("inbound_ad_conversions", env, env["plan"])
    check(out.head.startswith("Would stage 3 Google conversions, 4 Meta CRM events, 1 Meta Lead event") and out.batch == 0
          and ledger.batches() == [],
          "a plan run counts what it would send: Google from the qualified stage to the contract, Meta through the "
          "closing, and the Lead for a clean site lead")
    check(out.tally.get("not sent: the person declined ad data use") == 1, "a person who declined ad data use is never sent")
    config.MODE = "live"
    out = _sweep("inbound_ad_conversions", env, env["live"])
    b = ledger.batch(out.batch) if out.batch else {}
    items = b.get("items") or []
    g_items = [it for it in items if it["platform"] == "google"]
    m_items = [it for it in items if it["platform"] == "meta" and it["stage"] != "lead"]
    leads = [it for it in items if it["stage"] == "lead"]
    check(b.get("kind") == "ad_conversions" and b.get("stage") == "inbound_ad_conversions" and len(g_items) == 3
          and len(m_items) == 4 and len(leads) == 1, "a live run stages them as batch kind ad_conversions on the conversions stage")
    blob = json.dumps(items)
    check("pat@example.com" not in blob and "8655550110" not in blob and PUBLIC_IP not in blob and UA not in blob
          and g_items[0]["hashed_email"], "the batch holds hashed details, never a plain email or phone, the browser's address or its user agent")
    check([it["stage"] for it in g_items] == ["qualified", "appointment", "contract"]
          and [it["value"] for it in g_items] == [720.0, 2160.0, 9000.0],
          "each stage goes at the fee times its close rate ($12,000 here: qualified $720, appointment $2,160, contract $9,000)")
    closed = [it for it in m_items if it["stage"] == "closed"]
    check(closed and closed[0]["rank"] == 5 and closed[0]["user_data"].get("lead_id") == int(LEAD_AD),
          "a closing is the fifth stage, and the lead ad's own id goes to Meta")
    check(len({it["event_id"] for it in m_items + leads}) == 5, "every Meta event carries its own id")
    check(leads and leads[0]["kind"] == "website" and leads[0]["event_id"] == "ev.1763300000000.abc"
          and leads[0]["event_source_url"].startswith("https://www.example.com/sell"),
          "a clean site lead's Lead carries the page's own event id, so a browser Lead with that id is deduped")
    check(not any(it["record_uuid"] in ("rec-s", "rec-o", "rec-d") for it in items),
          "sold (someone else bought it), an organic lead and a declined person are all left out")

    rel_now = NOW + timedelta(hours=1)
    res = release.run(out.batch, commit=True, now=rel_now)
    ing = google.ingests
    check(len(ing) == 3 and [i["destinations"][0]["productDestinationId"] for i in ing] == ["100", "111", "222"]
          and all(i["destinations"][0]["operatingAccount"] == {"accountType": "GOOGLE_ADS", "accountId": "1234567890"}
                  for i in ing), "Google gets one Data Manager request per conversion action, on the ads account")
    ev0 = ing[0]["events"][0] if ing else {}
    check(ev0.get("transactionId") == "sift-%d-qualified" % l_g and ev0.get("adIdentifiers") == {"gclid": "gc-10"}
          and ev0.get("conversionValue") == 720.0 and "consent" not in ev0 and ing[0].get("encoding") == "HEX"
          and (ev0.get("userData") or {}).get("userIdentifiers"),
          "each event carries the click id, the stage value, the transaction id and hashed details, and no consent the person never gave")
    check(not ads.uploads, "the Data Manager path makes no Google Ads API upload and needs no developer token")
    events = json.loads(graph.posts[-1][1]["data"]) if graph.posts else []
    crm_ev = [e for e in events if e["action_source"] == "system_generated"]
    web_ev = [e for e in events if e["action_source"] == "website"]
    check(len(crm_ev) == 4 and all(e["custom_data"]["event_source"] == "crm" and e["custom_data"]["lead_event_source"] == "SiftStack"
                                   for e in crm_ev), "Meta gets the four stages as CRM events naming the CRM")
    check(len(web_ev) == 1 and web_ev[0]["user_data"].get("client_ip_address") == PUBLIC_IP
          and web_ev[0]["user_data"].get("client_user_agent") == UA and web_ev[0]["event_id"] == "ev.1763300000000.abc",
          "the site lead's Lead reads the browser's address and user agent from the lead itself, at send time")
    check(res.get("sent") == 8 and res["results"]["Google conversion(s)"] == 3 and res["results"]["Meta event(s)"] == 5,
          "the release says how many went to each platform")
    check(ia._sent_rank("google", l_g) == 4 and ia._sent_rank("meta", l_m) == 5 and ia._lead_sent(l_w),
          "what went is marked, so nothing is sent twice")
    check(len(history.kv_items(ia.DM_REQ)) == 3 and history.kv_get(ia.DM_LAST_OK),
          "each Data Manager request id is kept until Google says what it did with it")

    google.statuses["req-1"] = {"requestStatusPerDestination": [{"requestStatus": "SUCCESS"}]}
    google.statuses["req-3"] = {"requestStatusPerDestination": [{"requestStatus": "FAILED", "errorInfo": {"errorCounts": [
        {"reason": "PROCESSING_ERROR_REASON_INTERNAL_ERROR", "recordCount": "1", "recordIndices": ["0"]}]}}]}
    early = ia.check_requests(rel_now + timedelta(minutes=10))
    check(early["checked"] == 0 and not google.asked, "a request is not read before Google's 30 minutes are up")
    c1 = ia.check_requests(rel_now + timedelta(minutes=40))
    check(c1["checked"] == 3 and c1["retry"] == 1
          and any("Google refused 1 conversion: Google had an internal error" in p for p in c1["problems"]),
          "Google's answer is read: a refusal is said in plain words")
    check(ia._sent_rank("google", l_g) == 3 and len(history.kv_items(ia.DM_REQ)) == 1,
          "a refusal that clears on its own lowers the mark so the contract goes again; the one still processing is kept")
    c2 = ia.check_requests(rel_now + timedelta(hours=25))
    check(any("has not finished 1 conversion" in p and "a day later" in p for p in c2["problems"]),
          "a request Google is still processing a day later is said")
    out2 = _sweep("inbound_ad_conversions", env, env["live"], now=NOW + timedelta(hours=2))
    b2 = ledger.batch(out2.batch) if out2.batch else {}
    check([(it["platform"], it["stage"]) for it in b2.get("items") or []] == [("google", "contract")],
          "the next run sends only what Google did not take")
    crm.statuses["rec-g"] = "Dead Lead"
    res = release.run(out2.batch, commit=False, now=NOW + timedelta(hours=2))
    check(res["sent"] == 0 and res["would_hold"].get("the record is no longer at contract") == 1,
          "a release checks the record again: a lead that fell back is held")

    # the Google Ads API path, on request
    ia.POLICY = env["api"]
    l_a = env["l_a"] = _lead(20, "google_ads", "rec-a", {"gclid": "gc-20"}, email="ann@example.com")
    crm.statuses["rec-a"] = "Appointment Set"
    out3 = _sweep("inbound_ad_conversions", env, env["api"], now=NOW + timedelta(hours=3))
    b3 = ledger.batch(out3.batch) if out3.batch else {}
    check([(it["platform"], it["stage"]) for it in b3.get("items") or []] == [("google", "qualified"), ("google", "appointment")],
          "an appointment sends the qualified stage first, then the appointment")
    ads.reject_index = 1
    before = len(google.ingests)
    try:
        res = release.run(out3.batch, commit=True, now=NOW + timedelta(hours=3))
    finally:
        ads.reject_index = None
    up = ads.uploads[-1] if ads.uploads else {}
    convs = up.get("conversions") or []
    check(up.get("partialFailure") is True and len(convs) == 2 and convs[0]["gclid"] == "gc-20"
          and convs[0]["orderId"] == "sift-%d-qualified" % l_a and all("consent" not in c for c in convs)
          and len(google.ingests) == before,
          "with google_upload ads_api the stages go through the Google Ads API instead, partialFailure on, no consent written")
    check(res["sent"] == 1 and res["results"]["held back"] == 1 and ia._sent_rank("google", l_a) == 1,
          "a row Google refused is held and not marked sent")


# ---------------------------------------------------------------------- auto release
def _auto(check, env: dict) -> None:
    from inbound import datamanager, history
    from .autopilot import inbound_ads as ia, ledger
    crm, google = env["crm"], env["google"]
    ia.POLICY = env["auto"]
    config.MODE = "live"
    l_b = _lead(21, "google_ads", "rec-b", {"gclid": "gc-21"}, email="bo@example.com")
    crm.statuses["rec-b"] = "Hot Lead"
    n_batches, n_ing = len(ledger.batches()), len(google.ingests)
    out = _sweep("inbound_ad_conversions", env, env["auto"], now=NOW + timedelta(hours=4))
    check(out.head.startswith("Sent 2 of 2 Google conversions at once (auto release is on)") and out.batch == 0
          and len(ledger.batches()) == n_batches, "with auto release on a live stage sends at once and stages nothing")
    new = google.ingests[n_ing:]
    check(sorted(i["destinations"][0]["productDestinationId"] for i in new) == ["100", "111"]
          and ia._sent_rank("google", l_b) == 1 and ia._sent_rank("google", env["l_a"]) == 2,
          "a Hot Lead is the qualified stage and went to the Qualified Lead action; the appointment Google refused before went again")
    google.refuse = DISABLED
    l_c = _lead(22, "google_ads", "rec-c", {"gclid": "gc-22"})
    crm.statuses["rec-c"] = "Warm Lead"
    out = _sweep("inbound_ad_conversions", env, env["auto"], now=NOW + timedelta(hours=5))
    err = json.loads(history.kv_get(ia.DM_LAST_ERROR) or "{}")
    check(out.head.startswith("Tried to send 1 Google conversion, and none went")
          and any("The Data Manager API is not turned on" in p for p in out.problems),
          "a refused request says in plain words that the API is off, and how to turn it on")
    check(err.get("reason") == "SERVICE_DISABLED" and err.get("fix") == datamanager.ENABLE_FIX and ia._sent_rank("google", l_c) == 0,
          "the last refusal is kept for the doctor, and nothing is marked sent, so it goes again")
    out = _sweep("inbound_ad_conversions", env, env["auto"], now=NOW + timedelta(hours=6))
    check(out.head.startswith("Sent 1 of 1 Google conversion at once") and ia._sent_rank("google", l_c) == 1,
          "once the API is on, the next run sends it")
    check(history.kv_get(ia.DM_LAST_ERROR) == "",
          "a request Google takes clears the kept refusal, so the doctor stops showing a fixed problem")


# ---------------------------------------------------------------------- the quarter-hourly stage
def _fast(check, env: dict) -> None:
    from .autopilot import ledger
    crm, log = env["crm"], env["log"]
    _lead(23, "google_ads", "rec-n", {"gclid": "gc-23"}, email="noa@example.com")
    crm.statuses["rec-n"] = "Appointment Set"
    t0 = NOW + timedelta(hours=7)
    log.add("rec-n", "Appointment Set", t0 - timedelta(minutes=10))
    syncs = log.syncs
    out = _sweep("inbound_conversions_now", env, env["plan"], now=t0)
    check(out.head.startswith("Would stage 2 Google conversions: inbound leads whose status changed in the last quarter hour")
          and out.batch == 0 and log.syncs == syncs + 1,
          "a plan run reads the status changes from the log copy and says what it would stage")
    config.MODE = "live"
    t1 = t0 + timedelta(minutes=15)
    out = _sweep("inbound_conversions_now", env, env["live"], now=t1)
    b = ledger.batch(out.batch) if out.batch else {}
    check(b.get("kind") == "ad_conversions" and b.get("stage") == "inbound_ad_conversions"
          and [(it["platform"], it["stage"]) for it in b.get("items") or []] == [("google", "qualified"), ("google", "appointment")]
          and "for a person to release" in out.head,
          "a live run stages them under the conversions stage, for a person to release")
    again = _sweep("inbound_conversions_now", env, env["live"], now=t1 + timedelta(minutes=15))
    check(again.batch == 0 and not again.head, "the next quarter hour does not stage what is already waiting, and says nothing")
    env["t_fast"] = t1 + timedelta(minutes=15)


# ---------------------------------------------------------------------- the DataSift webhook workflow
def _webhook(check, env: dict) -> None:
    from inbound import history
    from .autopilot import inbound_ads as ia, ledger
    from .workflows import ad_conversion_now as acn
    crm = env["crm"]
    config.MODE = "live"
    recent = _stamp(datetime.now(timezone.utc) - timedelta(days=1))     # the workflow reads the real clock
    l_p = _lead(24, "meta", "rec-p", {}, source_form="meta_lead_ad", external_id="1200000000009024", email="pia@example.com",
                received_at=recent)
    crm.statuses["rec-p"] = "under_contract"
    t = task("ad_conversion_now", {"record": "rec-p"})
    r = acn.run(t)
    said = acn.say(r)
    check(r.get("ok") and r.get("status") == "pending" and r.get("stage") == "contract" and history.kv_get(ia.PENDING + "rec-p")
          and said.startswith("Lead %d reached contract" % l_p) and "Auto release is off, so a person releases it." in said
          and _no_dash(said), "the webhook keeps the record for the next run when auto release is off, and says so")
    check(acn.render(t, r) == "",
          "an ordinary answer posts nothing: the sequence fires for every record in the account, inbound or not")
    out = _sweep("inbound_conversions_now", env, env["live"], now=env.get("t_fast", NOW) + timedelta(minutes=15))
    b = ledger.batch(out.batch) if out.batch else {}
    check([(it["platform"], it["stage"]) for it in b.get("items") or []] == [("meta", "qualified"), ("meta", "appointment"),
                                                                           ("meta", "contract")]
          and not history.kv_get(ia.PENDING + "rec-p"),
          "the next quarter hour reads the record the webhook named and stages its stages; the mark is cleared")
    r = acn.run(task("ad_conversion_now", {}))
    check(not r.get("ok") and "named no record" in r.get("problem", "") and acn.render({}, r).startswith("No conversion sent"),
          "a webhook with no record is answered, not raised, and that failure is the one thing posted")
    r = acn.run(task("ad_conversion_now", {"record": "rec-unknown"}))
    check(r.get("ok") and r.get("status") == "not_inbound" and "not an inbound lead" in acn.say(r) and acn.render({}, r) == "",
          "a record that is not an inbound lead sends nothing, the answer says why, and nothing is posted")
    ia.POLICY = env["auto"]
    l_q = _lead(25, "google_ads", "rec-q", {"gclid": "gc-25"}, received_at=recent)
    crm.statuses["rec-q"] = "Hot Lead"
    r = acn.run(task("ad_conversion_now", {"record": "rec-q"}))
    check(r.get("ok") and r.get("status") == "sent" and r.get("count") == 1 and ia._sent_rank("google", l_q) == 1
          and acn.say(r).startswith("Lead %d reached qualified: sent 1 Google conversion at once" % l_q),
          "with auto release on, the webhook sends the stage at once")
    steps = acn.conversion_setup_steps("https://agents.example.test", "s3cr3t")
    check(len(steps) == 5 and "optional" in steps[0] and "https://agents.example.test/hooks/datasift/s3cr3t/inbound-conversion" in steps[1]
          and "Property Status Change" in steps[2] and all(_no_dash(s) for s in steps),
          "the app steps for the optional sequence name the hook and the trigger")


# ---------------------------------------------------------------------- intake's Meta Lead
def _lead_event(check, env: dict) -> None:
    from inbound import history
    from .autopilot import inbound_ads as ia, ledger
    body = {"key": "p:8655550126", "received_at": _stamp(NOW), "source_form": "website", "email": "ivy@example.com",
            "phone": "8655550126", "attribution": {"landing_url": "https://www.example.com/sell", "client_user_agent": UA,
                                                   "client_ip": PUBLIC_IP, "event_id": "ev.5550126.x",
                                                   "fbp": "fb.1.1.5550126"},
            "quality": {"junk": False, "flags": [], "checked_at": _stamp(NOW)}}
    lid = history.add_lead(body, "meta", "test", "created", "rec-i")
    t = NOW + timedelta(hours=8)
    check(ia.lead_event(body, lid, record_uuid="rec-i", live=True, pol=env["plan"], now=t) == {},
          "with the conversions stage in plan, intake stages no Lead")
    config.MODE = "live"
    later = "Meta's server-side Lead event goes in the next daily conversions batch, for a person to release"
    dry = ia.lead_event(body, lid, record_uuid="rec-i", live=False, pol=env["live"], now=t)
    check(dry.get("line") == later, "a dry intake says Meta's Lead waits for the daily batch")
    before = set(ia._staged_conv(ia.CONV_STAGE))
    got = ia.lead_event(body, lid, record_uuid="rec-i", live=True, pol=env["live"], now=t)
    check(got.get("line") == later and not got.get("batch") and set(ia._staged_conv(ia.CONV_STAGE)) == before,
          "without auto release a live intake stages no one-item batch: the daily run carries the day's Leads in one")
    row = {"id": lid, "received_at": body["received_at"], "status": "created", "source": "website", "record_uuid": "rec-i"}
    swept = ia._lead_items([row], "5550100", ia.conv_settings(env["live"].stage("inbound_ad_conversions")), set(), t,
                           Counter(), [])
    check(len(swept) == 1 and swept[0]["kind"] == "website" and PUBLIC_IP not in json.dumps(swept)
          and UA not in json.dumps(swept),
          "the daily run picks that Lead up for its batch, with no browser details in the item")
    junk = dict(body, key="p:8655550127", quality={"junk": True, "flags": ["out_of_area"], "checked_at": _stamp(NOW)})
    jid = history.add_lead(junk, "meta", "test", "created", "rec-j")
    check(ia.lead_event(junk, jid, record_uuid="rec-j", live=True, pol=env["live"], now=t) == {},
          "a lead that failed the junk checks never goes to Meta as a Lead")


# ---------------------------------------------------------------------- the Meta micro setups
def _micro(check, env: dict) -> None:
    from inbound import history
    from . import release
    from .autopilot import inbound_ads as ia, ledger, sweep
    graph, p = env["graph"], env["profile"]
    for i, day in enumerate(("2026-11-14", "2026-11-15", "2026-11-16")):
        lid = _lead(40 + i, "meta", "", {"adset_id": MICRO_B}, source_form="meta_lead_ad", received_at=day + "T15:00:00Z")
        ia._mark_stage(lid, 1)                              # the CRM marked each one qualified
    rows = {r["adset_id"]: r for r in ia.micro_setups(graph, "act_5550100", p, date(2026, 11, 16), NOW)["rows"]}
    s = (rows.get(MICRO_B) or {}).get("stats") or {}
    check(s.get("leads") == 3 and s.get("leads_3d") == 3 and s.get("spend_3d") == 144 and s.get("spend_7d") == 240
          and s.get("daily_budget") == 50 and s.get("hours_since_change", 0) >= 24,
          "a micro setup's numbers: spend from Meta, qualified leads from the CRM's stages, the budget, the last change")
    check((rows.get(MICRO_B) or {}).get("verdict") == "step_up" and (rows.get(MICRO_B) or {}).get("daily_next") == 100
          and (rows.get(MICRO_A) or {}).get("verdict") == "pause",
          "three qualified leads in three days at $48 each steps up to $100; three target costs over ten days with none pauses")
    out = _sweep("inbound_ads_watch", env, env["plan"])
    up = [ln for ln in out.lines if ln.startswith("AS06 Pick your closing date")]
    check(up and "$144 over 3 days, 3 qualified leads at $48, under the $150 target: step up from $50 to $100 a day" in up[0]
          and "(would stage for a person to release)" in up[0], "the watch says the step up in plain words and stages nothing in plan")
    config.MODE = "live"
    out = _sweep("inbound_ads_watch", env, env["live"])
    b = ledger.batch(out.batch) if out.batch else {}
    steps = {it["adset_id"]: it for it in b.get("items") or []}
    check(b.get("kind") == "ads_change" and b.get("stage") == "inbound_ads_watch" and (steps.get(MICRO_B) or {}).get("to") == 100
          and (steps.get(MICRO_A) or {}).get("to") == 0 and all(it["action"] == "meta_budget" for it in steps.values()),
          "a live watch stages the step up and the pause as Meta budget changes for a person to release")
    check(out.head.endswith("Staged 2 Meta budget changes as batch %d, for a person to release." % out.batch)
          and sweep.WAITING_RX.search(out.head), "the head says the budget changes wait for a person")
    again = _sweep("inbound_ads_watch", env, env["live"])
    check(again.batch == 0 and any("(already waiting in a batch for a person to release)" in ln for ln in again.lines),
          "the next morning does not stage the same change twice")
    rel_now = NOW + timedelta(hours=2)
    dry = release.run(out.batch, commit=False, now=rel_now)
    check(dry.get("dry") and dry.get("sent") == 2 and dry.get("of") == 2, "a dry release says it would change both budgets")
    graph.objects[MICRO_A]["updated_time"] = (rel_now - timedelta(hours=2)).isoformat()   # a person edited AS05 this morning
    graph.now = rel_now
    res = release.run(out.batch, commit=True, now=rel_now)
    posts_b = [x for x in graph.posts if x[0] == MICRO_B]
    check(res.get("results") == {"budget change(s)": 1, "held back": 1} and posts_b and posts_b[-1][1] == {"daily_budget": 10000}
          and graph.objects[MICRO_B]["daily_budget"] == "10000" and not [x for x in graph.posts if x[0] == MICRO_A],
          "the release reads each ad set fresh: AS06 goes to $100 a day (sent in cents) and reads back; AS05, edited "
          "by a person in the last 24 hours, is left alone")
    check(history.kv_get(ia.BUDGET_MARK + MICRO_B) and ledger.batch(out.batch)["status"] == "sent",
          "the change is remembered for the one-change-a-day rule")
    bid = ledger.batch_create("inbound_ads_watch", "ads_change", [
        {"key": "meta_budget|%s|x" % MICRO_B, "platform": "meta", "action": "meta_budget", "adset_id": MICRO_B,
         "adset": "AS06", "from": 100.0, "to": 150.0, "verdict": "step_up", "why": ""},
        {"key": "meta_budget|%s|x" % MICRO_A, "platform": "meta", "action": "meta_budget", "adset_id": MICRO_A,
         "adset": "AS05", "from": 70.0, "to": 0.0, "verdict": "pause", "why": ""}], 0.0)
    dry = release.run(bid, commit=False, now=rel_now + timedelta(hours=1))
    held = dry.get("would_hold") or {}
    check(dry.get("sent") == 0 and held.get("its budget was changed in the last 24 hours (one change a day)") == 1
          and held.get("its budget reads $50 now, not the $70 the watch saw") == 1,
          "one change per ad set per day, and never over a budget that no longer reads what the watch saw")
