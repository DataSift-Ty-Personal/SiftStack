"""The inbound team's paid ads (Penn): the seven workflows, the watch and the search terms, the negatives
release and the two KPI spend adapters, through fakes. The conversions, the Data Manager request checks, the
quarter-hourly stage, the webhook workflow, intake's Meta Lead and the Meta micro setups' budget release are in
selftest_inbound_tracking, which uses the fakes and the harness here.

Zero network. Google Ads, Google's Data Manager, Meta, SerpApi, Apify, the account log copy and the model are
fakes set at their injection points (gads.CLIENT, datamanager.CLIENT, meta.CLIENT, competitor_ads.SERP and
APIFY, inbound_ads.LOG, drafts.ASK, inbound_ads.CRM). This workstation's .env holds real vendor keys, so
drafting is switched off unless a fake model is set, and every client is set before a run. Its own agents
database, runs folder, data folder, workspaces and inbound store, set before anything else touches them.
Invented businesses, streets and numbers only (the 865-555-01xx range).
"""
from __future__ import annotations

import contextlib
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config
from .selftest_autopilot import EMPLOYEES

NOW = datetime(2026, 11, 17, 13, 30, tzinfo=timezone.utc)     # Tuesday 8:30am Eastern: yesterday is Mon Nov 16
YDAY = "2026-11-16"
WEEK_START = "2026-11-10"                                    # the watch's 7-day window starts here
MINE = {"adswatch": ("inbound_ads", "run_adswatch", "free", False, True),
        "searchterms": ("inbound_ads", "run_searchterms", "free", False, False),
        "adconversions": ("inbound_ads", "run_adconversions", "free", False, False),
        "adconvnow": ("inbound_ads", "run_adconvnow", "free", False, False)}
RELEASES = {"ads_change": ("autopilot.inbound_ads", "release_ads_change"),
            "ad_conversions": ("autopilot.inbound_ads", "release_ad_conversions")}
WORKFLOWS = ("ppc_plan", "keyword_plan", "meta_plan", "ad_copy", "ads_review", "competitor_ads", "ad_conversion_now")
ADAPTERS = {"google_ads": ("google_ads", "ADAPTER"), "meta_ads": ("meta_ads", "ADAPTER")}
MICRO_A, MICRO_B = "120200000000005", "120200000000006"       # two Meta micro setups (one ad set each)


# ---------------------------------------------------------------------- fakes
def camp(day, cid, name, cost, conv):
    return {"campaign": {"id": cid, "name": name, "status": "ENABLED"}, "segments": {"date": day},
            "metrics": {"costMicros": str(int(cost * 1e6)), "clicks": "12", "impressions": "300", "conversions": conv,
                        "conversionsValue": 0}}


def term(text, cid, cost, conv=0):
    return {"searchTermView": {"searchTerm": text, "status": "NONE"}, "campaign": {"id": cid, "name": "Sellers Search"},
            "adGroup": {"name": "core"}, "metrics": {"costMicros": str(int(cost * 1e6)), "clicks": "2", "impressions": "20",
                                                     "conversions": conv}}


class FakeAds:
    """Stands where a gads.Ads stands: search() answers by the query's table, call() takes the writes."""

    def __init__(self, ready=True):
        self._ready = ready
        self.customer, self.login = "1234567890", ""
        self.queries, self.uploads, self.mutates = [], [], []
        self.campaigns = [camp("2026-11-03", "7", "Sellers Search", 40, 2), camp("2026-11-14", "7", "Sellers Search", 60, 0),
                          camp("2026-11-15", "7", "Sellers Search", 55, 0), camp(YDAY, "7", "Sellers Search", 70, 0)]
        self.terms = [term("wholesaling course knoxville", "7", 12.5), term("houses for sale knoxville", "7", 9.0),
                      term("we buy houses knoxville", "7", 40, 2), term("buy a house course", "7", 4.0)]
        self.negatives = [{"campaign": {"id": "7"}, "campaignCriterion": {"keyword": {"text": "jobs", "matchType": "BROAD"}}}]
        self.keywords = [{"campaign": {"id": "7"}, "adGroupCriterion": {"keyword": {"text": "we buy houses knoxville"}}},
                         {"campaign": {"id": "7"}, "adGroupCriterion": {"keyword": {"text": "buy my house course"}}}]
        self.policy = [{"adGroupAd": {"ad": {"id": "91"}, "status": "ENABLED", "policySummary": {
            "approvalStatus": "DISAPPROVED", "policyTopicEntries": [{"topic": "MISLEADING_CONTENT"}]}},
            "adGroup": {"name": "core"}, "campaign": {"id": "7", "name": "Sellers Search", "status": "ENABLED"}}]
        self.health = [{"campaign": {"id": "8", "name": "Brand", "status": "ENABLED", "servingStatus": "SERVING",
                                     "primaryStatus": "NOT_ELIGIBLE", "primaryStatusReasons": ["HAS_ADS_DISAPPROVED"]},
                        "campaignBudget": {"amountMicros": "20000000"}}]
        self.ideas = [{"text": "we buy houses knoxville", "keywordIdeaMetrics": {"avgMonthlySearches": "1300",
                       "competition": "HIGH", "highTopOfPageBidMicros": "15200000"}},
                      {"text": "cash buyers for houses near knoxville", "keywordIdeaMetrics": {"avgMonthlySearches": "210"}},
                      {"text": "houses for rent knoxville", "keywordIdeaMetrics": {"avgMonthlySearches": "9000"}}]
        self.reject_index = None

    def ready(self):
        return self._ready

    def missing(self):
        return [] if self._ready else ["GOOGLE_ADS_DEVELOPER_TOKEN", "ads.google_customer_id (or GOOGLE_ADS_CUSTOMER_ID)"]

    def search(self, query):
        self.queries.append(query)
        if "FROM search_term_view" in query:
            return self.terms
        if "FROM campaign_criterion" in query:
            return self.negatives
        if "FROM ad_group_criterion" in query:
            return self.keywords
        if "FROM ad_group_ad" in query:
            return self.policy
        if "primary_status" in query:
            return self.health
        if "FROM campaign" in query:
            return self.campaigns
        return []

    def call(self, method, path, body=None):
        if path.endswith(":uploadClickConversions"):
            self.uploads.append(body)
            out = {"results": [{} for _ in body["conversions"]]}
            if self.reject_index is not None:
                out["partialFailureError"] = {"code": 3, "message": "x", "details": [{"errors": [{
                    "message": "The click is too old.", "errorCode": {"conversionUploadError": "EXPIRED_EVENT"},
                    "location": {"fieldPathElements": [{"fieldName": "conversions", "index": self.reject_index}]}}]}]}
            return out
        if path.endswith("campaignCriteria:mutate"):
            self.mutates.append(body)
            return {"results": [{"resourceName": "customers/1234567890/campaignCriteria/7~%d" % i}
                                for i, _ in enumerate(body["operations"])]}
        if path.endswith(":generateKeywordIdeas"):
            return {"results": self.ideas}
        if path == "geoTargetConstants:suggest":
            return {"geoTargetConstantSuggestions": [{"geoTargetConstant": {"id": "1026339", "name": "Knoxville"}}]}
        if path == "customers:listAccessibleCustomers":
            return {"resourceNames": ["customers/1234567890"]}
        return {}


class DMResp:
    def __init__(self, status, body):
        self.status_code, self._b, self.text = status, body, json.dumps(body)

    def json(self):
        return self._b


class FakeGoogle:
    """Stands where inbound.googleapi.Google stands under a datamanager.Client: request() answers the two Data
    Manager routes. events:ingest gives a request id (or the error body set in `refuse`, once);
    requestStatus:retrieve answers what the test put in `statuses`, PROCESSING otherwise."""

    def __init__(self, ready=True):
        self._ready = ready
        self.ingests, self.asked, self.statuses, self.refuse = [], [], {}, None

    def missing(self):
        return [] if self._ready else ["INBOUND_GOOGLE_REFRESH_TOKEN"]

    def request(self, method, url, headers=None, **kw):
        if url.endswith("events:ingest"):
            if self.refuse is not None:
                body, self.refuse = self.refuse, None
                return DMResp(int((body.get("error") or {}).get("code") or 400), body)
            self.ingests.append(kw.get("json"))
            return DMResp(200, {"requestId": "req-%d" % len(self.ingests)})
        if url.endswith("requestStatus:retrieve"):
            rid = str((kw.get("params") or {}).get("requestId") or "")
            self.asked.append(rid)
            return DMResp(200, self.statuses.get(rid, {"requestStatusPerDestination": [{"requestStatus": "PROCESSING"}]}))
        return DMResp(404, {"error": {"code": 404, "message": "unknown path", "status": "NOT_FOUND"}})


class FakeLog:
    """Stands where agents.autopilot.activity stands: the brain's copy of the account log, status changes."""

    def __init__(self):
        self.rows, self.syncs, self.through = [], 0, None

    def add(self, uuid, to, when, frm=""):
        self.rows.append({"resource": uuid, "event_type": "property.status.updated", "at": when.isoformat(),
                          "when": when, "data": {"from": frm, "to": to, "by": "person"}})

    def sync(self, crm, group, now=None, max_calls=400, **kw):
        self.syncs += 1
        self.through = now
        return {"added": 0, "calls": 1, "through": now, "complete": True}

    def synced_through(self, group):
        return self.through

    def events(self, types=(), resource="", since=None, until=None, limit=0):
        out = [r for r in self.rows if (not resource or r["resource"] == resource)
               and (since is None or r["when"] >= since) and (until is None or r["when"] < until)]
        return sorted(out, key=lambda r: r["when"])


def insight(day, cid, name, spend, leads, **kw):
    r = {"campaign_id": cid, "campaign_name": name, "spend": str(spend), "impressions": "2000", "reach": "1200",
         "clicks": "40", "inline_link_clicks": "25", "inline_link_click_ctr": "1.25", "ctr": "2.0", "frequency": "1.7",
         "actions": [{"action_type": "lead", "value": str(leads)}] if leads else [], "date_start": day, "date_stop": day}
    r.update(kw)
    return r


def adset_row(aid, name, start, stop, spend, impressions=3000, frequency="1.4"):
    return {"adset_id": aid, "adset_name": name, "campaign_id": "c1", "campaign_name": "Sellers | Knox County | Leads",
            "spend": str(spend), "impressions": str(impressions), "reach": "1500", "inline_link_clicks": "40",
            "inline_link_click_ctr": "1.25", "frequency": frequency, "actions": [], "date_start": start, "date_stop": stop}


def adset_object(aid, name, start):
    return {"id": aid, "name": name, "status": "ACTIVE", "effective_status": "ACTIVE", "daily_budget": "5000",
            "start_time": start, "updated_time": start, "created_time": start, "campaign_id": "c1"}


class FakeGraph:
    """Stands where a meta.Graph stands. Two micro setups, both on the $50 first rung: AS05 has spent three
    target costs over ten days (no qualified lead unless a test adds some), AS06 started five days ago."""

    def __init__(self, ready=True, days_left=3):
        self.token = "tok-test" if ready else ""
        self.app_id, self.app_secret = "1", "s"
        self.days_left = days_left
        self.posts = []
        self.now = NOW                              # the time a budget change is stamped with
        self.daily = [insight("2026-11-15", "c1", "Sellers | Knox County | Leads", 30, 1),
                      insight(YDAY, "c1", "Sellers | Knox County | Leads", 25, 0)]
        self.adsets = [{"adset_id": "s1", "adset_name": "AS01 Sell it as it is", "spend": "120", "impressions": "3000",
                        "frequency": "5.2", "actions": [], "date_start": WEEK_START, "date_stop": YDAY},
                       adset_row(MICRO_A, "AS05 Inherited house", WEEK_START, YDAY, 336),
                       adset_row(MICRO_B, "AS06 Pick your closing date", WEEK_START, YDAY, 240)]
        self.objects = {MICRO_A: adset_object(MICRO_A, "AS05 Inherited house", "2026-11-07T14:00:00+0000"),
                        MICRO_B: adset_object(MICRO_B, "AS06 Pick your closing date", "2026-11-12T14:00:00+0000")}
        self.adset_life = [adset_row(MICRO_A, "AS05 Inherited house", "2026-11-07", YDAY, 480, impressions=6000),
                           adset_row(MICRO_B, "AS06 Pick your closing date", "2026-11-12", YDAY, 240)]
        self.adset_days = [adset_row(MICRO_A, "AS05 Inherited house", d, d, 48) for d in
                           ("2026-11-10", "2026-11-11", "2026-11-12", "2026-11-13", "2026-11-14", "2026-11-15", YDAY)] + \
                          [adset_row(MICRO_B, "AS06 Pick your closing date", d, d, 48) for d in
                           ("2026-11-12", "2026-11-13", "2026-11-14", "2026-11-15", YDAY)]
        self.ad_rows = [insight("2026-11-10", "c1", "Sellers", 460, 0, ad_id="a1", ad_name="Ad01 Sell it as it is",
                                inline_link_click_ctr="1.0", frequency="1.5"),
                        insight("2026-11-10", "c1", "Sellers", 200, 2, ad_id="a2", ad_name="Ad02 Pick your closing date")]
        self.ads = [{"id": "a1", "name": "Ad01 Sell it as it is", "effective_status": "DISAPPROVED", "configured_status": "ACTIVE",
                     "ad_review_feedback": {"global": {"Housing": "The ad targets in a way housing ads may not"}}},
                    {"id": "a3", "name": "Ad03 Old", "effective_status": "DISAPPROVED", "configured_status": "PAUSED"}]

    def ready(self):
        return bool(self.token)

    def missing(self):
        return [] if self.token else ["META_ACCESS_TOKEN"]

    def _do(self, method, path, params=None, data=None, token=None):
        if path == "debug_token":
            return {"data": {"is_valid": True, "expires_at": int(time.time() + self.days_left * 86400), "scopes": ["ads_read"]}}
        return {}

    def get(self, path, **params):
        if path.startswith("act_"):
            return {"name": "Example ads", "account_status": 1}
        if path in self.objects:
            return dict(self.objects[path])
        return {"id": "1"}

    def pages(self, path, max_pages=20, **params):
        if path.endswith("/ads"):
            return self.ads
        if path.endswith("/adsets"):
            return [dict(o) for o in self.objects.values()]
        level = params.get("level")
        if level == "adset":
            if params.get("time_increment"):
                return self.adset_days
            since = str((params.get("time_range") or {}).get("since") or "")
            return self.adset_life if since < WEEK_START else self.adsets
        if level == "ad":
            return self.ad_rows
        return self.daily

    def post(self, path, data):
        if path in self.objects:
            o = self.objects[path]
            if "daily_budget" in data:
                o["daily_budget"] = str(data["daily_budget"])
            if "status" in data:
                o["status"] = o["effective_status"] = data["status"]
            o["updated_time"] = self.now.isoformat()
            self.posts.append((path, dict(data)))
            return {"success": True}
        self.posts.append((path, data))
        return {"events_received": len(json.loads(data["data"])), "fbtrace_id": "T1"}


class FakeCRM:
    def __init__(self, statuses):
        self.statuses, self.reads = dict(statuses), 0

    def record(self, uuid):
        self.reads += 1
        return {"uuid": uuid, "status": self.statuses.get(uuid, "new_lead")}


class FakeSerp:
    def __init__(self):
        self.paid, self.usd, self.asked = 0, 0.01, []

    def ready(self):
        return True

    def maps(self, q, lat, lng, **kw):
        self.paid += 1
        self.asked.append(("maps", q))
        return {"local_results": [{"title": "Sample Home Offers", "website": "https://sample-offers.example"},
                                  {"title": "Example Home Buyers", "website": "https://www.example.com"},
                                  {"title": "Demo House Buyers", "website": ""}]}

    def ads_transparency(self, text="", advertiser_id="", region="2840", fresh=False):
        self.paid += 1
        self.asked.append(("ads", text))
        name = "Sample Home Offers" if "sample" in text.lower() else "Demo House Buyers"
        return {"ad_creatives": [{"advertiser": name, "format": "text", "total_days_shown": 212, "details_link": "x"},
                                 {"advertiser": name, "format": "image", "total_days_shown": 9},
                                 {"advertiser": "Unrelated Roofing Co", "format": "text", "total_days_shown": 400}]}


def apify_items(run_input):
    old = (NOW - timedelta(days=200)).isoformat()
    new = (NOW - timedelta(days=2)).isoformat()
    return [{"pageName": "Sample Home Offers", "startDate": old, "collationCount": 3,
             "snapshot": {"body": "We buy houses as-is for cash. No repairs and no agent fees.", "title": "Sell as-is",
                          "linkUrl": "https://sample-offers.example/offer", "displayFormat": "VIDEO"}},
            {"pageName": "Sample Home Offers", "startDate": new,
             "snapshot": {"body": "Behind on payments? We can help you sell fast.", "displayFormat": "IMAGE"}}]


# ---------------------------------------------------------------------- the harness
@contextlib.contextmanager
def registered():
    """This area's kinds, releases, workflows and adapters registered for the length of the section, and put back
    exactly as they were (after integration the shared tables hold them already and nothing is added)."""
    from . import channels, release
    from .autopilot import policy, registry, sweep
    from .kpi_sources import registry as kreg
    from .workflows import REGISTRY
    added_extra = [k for k in MINE if k not in registry.EXTRA]
    registry.EXTRA.update({k: MINE[k] for k in added_extra})
    saved = (policy.KINDS, policy.NO_PRESETS, dict(policy.SPEND_BY_KIND), set(sweep.REPORT_KINDS),
             set(channels.FINDER_KINDS), dict(channels.KIND_DEPARTMENT))
    policy.KINDS = tuple(dict.fromkeys(tuple(policy.KINDS) + tuple(MINE)))
    policy.NO_PRESETS = tuple(dict.fromkeys(tuple(policy.NO_PRESETS) + tuple(MINE)))
    for k, row in MINE.items():
        policy.SPEND_BY_KIND.setdefault(k, row[2])
    sweep.REPORT_KINDS.add("adswatch")
    channels.FINDER_KINDS.update({"adswatch", "searchterms"})
    for k in MINE:
        channels.KIND_DEPARTMENT.setdefault(k, "marketing")
    added_rel = [k for k in RELEASES if k not in release.RELEASE]
    release.RELEASE.update({k: RELEASES[k] for k in added_rel})
    added_wf = [k for k in WORKFLOWS if k not in REGISTRY]
    REGISTRY.update({k: k for k in added_wf})
    added_ad = [k for k in ADAPTERS if k not in kreg.ADAPTERS]
    kreg.ADAPTERS.update({k: ADAPTERS[k] for k in added_ad})
    try:
        yield
    finally:
        for k in added_extra:
            registry.EXTRA.pop(k, None)
        policy.KINDS, policy.NO_PRESETS = saved[0], saved[1]
        policy.SPEND_BY_KIND.clear()
        policy.SPEND_BY_KIND.update(saved[2])
        sweep.REPORT_KINDS.clear()
        sweep.REPORT_KINDS.update(saved[3])
        channels.FINDER_KINDS.clear()
        channels.FINDER_KINDS.update(saved[4])
        channels.KIND_DEPARTMENT.clear()
        channels.KIND_DEPARTMENT.update(saved[5])
        for k in added_rel:
            release.RELEASE.pop(k, None)
        for k in added_wf:
            REGISTRY.pop(k, None)
        for k in added_ad:
            kreg.ADAPTERS.pop(k, None)


def playbook(mode: str = "plan", **conv) -> dict:
    block = {"kind": "adconversions", "owner": "ads", "mode": mode, "schedule": "06:50",
             "google_actions": {"qualified": "100", "appointment": "111", "contract": "222", "closed": "333"},
             "meta_dataset": "5555"}
    block.update(conv)
    return {"business": {"tz": "America/New_York", "hours": "09:00-18:00", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
            "caps": {"daily_usd": 25, "record_usd": 1.0}, "people": {"callers": ["Sam"]},
            "stages": {"inbound_ads_watch": {"kind": "adswatch", "owner": "ads", "mode": mode, "schedule": "08:25"},
                       "inbound_search_terms": {"kind": "searchterms", "owner": "ads", "mode": mode, "schedule": "Mon 07:10"},
                       "inbound_ad_conversions": block,
                       "inbound_conversions_now": {"kind": "adconvnow", "owner": "ads", "mode": mode,
                                                   "schedule": "every 15 min 08:00-20:00 daily"}}}


_TASK = [100]


def task(workflow: str, inputs: dict | None = None, details: str = "") -> dict:
    _TASK[0] += 1
    return {"id": _TASK[0], "agent": "ads", "workflow": workflow, "source": "slack", "slack_channel": "C1",
            "slack_thread": "1.%d" % _TASK[0], "payload": json.dumps({"inputs": inputs or {}, "details": details})}


def _no_dash(text: str) -> bool:
    return chr(0x2014) not in (text or "") and chr(0x2013) not in (text or "")


ENV_KEYS = ("INBOUND_DATA_DIR", "AGENTS_DATA_DIR", "INBOUND_DRAFTS", "INBOUND_PROFILE_JSON", "INBOUND_SPEND_WHEN_DRY",
            "SERPAPI_KEY", "APIFY_TOKEN", "META_LEAD_EVENT_SOURCE", "INBOUND_GOOGLE_UPLOAD")


@contextlib.contextmanager
def harness(tmp, name: str = "inbound_ads"):
    """The section's own database, folders and inbound store, every outside client a fake, this area's kinds
    registered; everything put back afterwards. Yields the invented example profile."""
    from . import store
    base = Path(tmp) / name
    keep = (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.WORKSPACES_DIR, config.MODE)
    env_keep = {k: os.environ.get(k) for k in ENV_KEYS}
    config.DATA_DIR = base
    config.DB_PATH = base / "agents.db"
    config.RUNS_DIR = base / "runs"
    config.WORKSPACES_DIR = base / "workspaces"
    base.mkdir(parents=True, exist_ok=True)
    os.environ["INBOUND_DATA_DIR"] = str(base / "inbound")
    os.environ["AGENTS_DATA_DIR"] = str(base)
    os.environ["INBOUND_DRAFTS"] = "off"                  # no real model, whatever this machine's .env holds
    for k in ("INBOUND_PROFILE_JSON", "INBOUND_SPEND_WHEN_DRY", "APIFY_TOKEN", "META_LEAD_EVENT_SOURCE",
              "INBOUND_GOOGLE_UPLOAD"):
        os.environ.pop(k, None)
    store.init()
    from inbound import datamanager, drafts, gads, meta
    from inbound import profile as profile_mod
    from .autopilot import inbound_ads
    from .workflows import ad_copy, ads_review, competitor_ads, keyword_plan, meta_plan, ppc_plan
    saved = (gads.CLIENT, meta.CLIENT, datamanager.CLIENT, drafts.ASK, competitor_ads.SERP, competitor_ads.APIFY,
             competitor_ads.NOW, ads_review.FILES, inbound_ads.CRM, inbound_ads.POLICY, inbound_ads.LOG)
    profiled = (inbound_ads, ppc_plan, keyword_plan, meta_plan, ad_copy, ads_review, competitor_ads)
    try:
        example = profile_mod.load(example_ok=True)
        example["ads"]["meta_ad_account"] = "act_5550100"        # an invented ad account, so Meta reads as connected
        for m in profiled:
            m.PROFILE = example
        gads.CLIENT, meta.CLIENT = FakeAds(), FakeGraph()
        datamanager.CLIENT = datamanager.Client(google=FakeGoogle())
        inbound_ads.LOG = FakeLog()
        competitor_ads.NOW = NOW
        with registered():
            yield example
    finally:
        (gads.CLIENT, meta.CLIENT, datamanager.CLIENT, drafts.ASK, competitor_ads.SERP, competitor_ads.APIFY,
         competitor_ads.NOW, ads_review.FILES, inbound_ads.CRM, inbound_ads.POLICY, inbound_ads.LOG) = saved
        for m in profiled:
            m.PROFILE = None
        config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.WORKSPACES_DIR, config.MODE = keep
        for k, v in env_keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def run(check, tmp: Path) -> None:
    with harness(tmp) as example:
        _workflows(check, example)
        _stages(check, example)
        _kpi(check)
        _blocks(check)


def ledger_empty() -> bool:
    from .autopilot import ledger
    return ledger.batches() == []


# ---------------------------------------------------------------------- workflows
def _workflows(check, example: dict) -> None:
    from inbound import adsexport, compliance, drafts, gads, history, meta, spendcap
    from . import store
    from .workflows import ad_copy, ads_review, competitor_ads, handler, keyword_plan, meta_plan, ppc_plan
    for name in WORKFLOWS:
        check(handler(name) is not None, "%s is a registered workflow with run and render" % name)

    t = task("ppc_plan", {"monthly_budget": "$1,500"})
    r = ppc_plan.run(t)
    files = Path(r.get("run_dir", "")) / "files"
    csv_text = (files / r["files"][0]).read_text(encoding="utf-8") if r.get("ok") else ""
    check(r.get("ok") and r["monthly"] == 1500 and abs(r["daily"] - 49.34) < 0.01 and r["problems"] == [],
          "ppc_plan turns $1,500 a month into a plan at $49.34 a day with no problems")
    check("Responsive search ad" in csv_text and ",Paused," in csv_text and "Negative Phrase" in csv_text
          and "we buy houses knoxville" in csv_text, "the Editor file holds paused ads, keywords and the phrase negatives")
    plan = json.loads((files / "plan.json").read_text(encoding="utf-8")) if r.get("ok") else {"ad_groups": []}
    bad = [(g["name"], x) for g in plan["ad_groups"] for x in g["headlines"] + g["descriptions"]
           if not compliance.passes(x, "google_ad")]
    rsa = [g["name"] for g in plan["ad_groups"] if adsexport.check_rsa(g["headlines"], g["descriptions"], g["path1"], g["path2"])]
    check(not bad and not rsa, "every ad line in the plan passes the seller rules and every set passes Google's limits")
    text = ppc_plan.render(t, r)
    check("all paused" in text and "Google Ads Editor" in text and "invented example" in text and _no_dash(text),
          "the answer says paused, how to import, and that the example business is not real")
    check(history.drafts("ppc_plan") and history.drafts("ppc_plan")[0]["body"]["daily"] == r.get("daily"),
          "the plan is kept in the inbound history for Nova's reports")
    r = ppc_plan.run(task("ppc_plan", {}))
    check(r.get("ok") and r["monthly"] == 3000, "no budget typed falls back to the profile's monthly budget")
    ppc_plan.PROFILE = {}
    r = ppc_plan.run(task("ppc_plan", {"monthly_budget": "1500"}))
    check(not r.get("ok") and "no inbound business profile" in r["problem"] and "business.name" in r.get("missing", []),
          "with no profile the plan says what to set up instead of raising")
    ppc_plan.PROFILE = example

    t = task("keyword_plan")
    r = keyword_plan.run(t)
    check(r.get("ok") and r["volumes"] >= 1 and r["top"][0][0] == "we buy houses knoxville" and r["top"][0][1] == 1300,
          "keyword_plan merges Keyword Planner's monthly searches into the universe")
    check(all("rent" not in i[0] for i in r.get("ideas") or []) and any("cash buyers" in i[0] for i in r.get("ideas") or []),
          "new ideas from Keyword Planner are held to the negative list (renters out)")
    gads.CLIENT = FakeAds(ready=False)
    r = keyword_plan.run(task("keyword_plan"))
    check(r.get("ok") and r["volumes"] == 0 and "not connected" in r["note"], "with no Google Ads the universe still ships, with a note")
    gads.CLIENT = FakeAds()

    t = task("meta_plan", {"monthly_budget": "1500"})
    r = meta_plan.run(t)
    md = (Path(r["run_dir"]) / "files" / "meta_plan.md").read_text(encoding="utf-8") if r.get("ok") else ""
    check(r.get("ok") and r["ad_sets"] == 1 and r["bench"] == 6 and r["problems"] == [] and "Housing" in md,
          "meta_plan builds a Housing campaign: 1 live micro setup at $1,500 a month, 6 on the bench, no problems")
    check("Housing special ad category" in meta_plan.render(t, r) and "paused" in meta_plan.render(t, r),
          "the Meta answer names the category and says paused")

    # ad_copy: the bank alone, then a model whose bad lines are left out
    t = task("ad_copy", {"channel": "google", "angle": "as-is no repairs"})
    r = ad_copy.run(t)
    check(r.get("ok") and r["group"] == "as_is" and r["problems"] == [] and r["source"] == "copy bank"
          and 8 <= len(r["headlines"]) <= 15, "with no model, ad_copy answers from the copy bank, clean")
    calls = []

    def fake_model(system, user):
        calls.append(system)
        if "responsive search ads" in system:
            return json.dumps({"headlines": ["Sell Your House Fast!", "Facing Foreclosure? Call Us", "Fair Offer in Knoxville",
                                             "We Buy Houses Knoxville TN"],
                               "descriptions": ["Call 865-555-0101 today for top dollar.",
                                                "Sell as-is and skip the repairs, the showings and the agent fees in Knox County."]}), 900, 300
        return json.dumps({"primary_texts": ["Behind on payments? We buy houses fast.",
                                             "We buy houses in Knox County in any condition, and you pick the day you close."],
                           "headlines": ["Sell your house as-is", "Inherited a house? Sell it"], "description": "Local buyer"}), 900, 300

    os.environ["INBOUND_DRAFTS"] = "on"
    drafts.ASK = fake_model
    try:
        t = task("ad_copy", {"channel": "google", "angle": "sell fast"})
        r = ad_copy.run(t)
        rej = [x["line"] for x in r.get("rejected") or []]
        check(r.get("ok") and "Sell Your House Fast!" in rej and "Call 865-555-0101 today for top dollar." in rej
              and "Fair Offer in Knoxville" in r["headlines"] and r["problems"] == [],
              "a model line with an exclamation mark or a phone number and a price claim is left out; good lines stay")
        check(any("Facing Foreclosure" in w for w in r.get("warnings") or []),
              "a Google line naming a situation passes with a warning for a person to read")
        check(store.spent(task_id=t["id"]) > 0 and spendcap.usd_today() > 0,
              "the model's cost is booked to the task and to the inbound team's day cap")
        t = task("ad_copy", {"channel": "facebook", "angle": "any condition"})
        r = ad_copy.run(t)
        rej = [x["line"] for x in r.get("rejected") or []]
        check(r.get("ok") and r["angle_key"] == "condition" and "Behind on payments? We buy houses fast." in rej
              and "Inherited a house? Sell it" in rej and len(r["primary"]) == 3,
              "on Meta a line that implies the reader's situation is left out and the bank fills the set")
        check(all(compliance.passes(x, "meta_ad", extra={"in_housing_category": True}) for x in r.get("primary") or []),
              "every Meta line shown passes the personal attributes policy")
        check(_no_dash(ad_copy.render(t, r)), "the copy answer carries no dash")
    finally:
        drafts.ASK = None
        os.environ["INBOUND_DRAFTS"] = "off"
    r = ad_copy.run(task("ad_copy", {"channel": "radio", "angle": "x"}))
    check(not r.get("ok") and "google or meta" in r["problem"], "an unknown channel is answered, not raised")

    # ads_review: both platforms, then a report posted in the thread
    history.add_lead({"key": "p:8655550111", "received_at": (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                      "source_form": "website"}, "google_ads", "click id from Google Ads", "created")
    t = task("ads_review", {"days": "7"})
    r = ads_review.run(t)
    joined = "\n".join(r.get("sections") or [])
    check(r.get("ok") and "Google: $225" in joined and "1 in the CRM" in joined and "Meta: $55" in joined,
          "ads_review sets each platform's own count beside the leads the CRM credited to it")
    check(any(n["negative"] == "course" for n in r.get("negatives") or []) and any("disapproved" in f for f in r.get("findings") or []),
          "ads_review lists search terms worth a negative and the disapproved ads")
    check(any(v["verdict"] == "pause" and "Ad01" in v["ad"] for v in r.get("verdicts") or []),
          "a Meta ad that spent three target costs per lead with nothing is named for pausing")
    steps = r.get("steps") or []
    check(any(s.startswith("Google bidding: step 1 of 5") for s in steps)
          and any(s.startswith("Meta goal: Leads. Conversion leads needs Meta's instant form") for s in steps)
          and any(s.startswith("Match keys over 30 days (1 lead)") for s in steps),
          "the review says the Google bidding step, the Meta goal and the match keys on the last 30 days' leads")
    micro = r.get("micro") or []
    check(len(micro) == 2 and any(m.startswith("AS05 Inherited house") and "pause it" in m for m in micro)
          and any(m.startswith("AS06 Pick your closing date") for m in micro),
          "each Meta micro setup is judged on its cost per qualified lead, AS05 named for pausing")
    said = ads_review.render(t, r)
    md = (Path(r["run_dir"]) / "files" / "ads_review.md").read_text(encoding="utf-8") if r.get("ok") else ""
    check("Micro setup AS05" in said and "Google bidding: step 1" in said and "## Bidding and tracking" in md
          and "## Meta micro setups (cost per qualified lead)" in md and _no_dash(said) and _no_dash(md),
          "the answer and the file carry the steps and the micro setups, no dash")
    check(ledger_empty(), "the review only says where a budget should move; it stages nothing")
    gads.CLIENT, meta.CLIENT = FakeAds(ready=False), FakeGraph(ready=False)
    ws = Path(config.WORKSPACES_DIR) / "ads" / "inbox" / "C1-1"
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "01-terms.csv").write_text("Search terms report\nNovember 1, 2026 - November 16, 2026\n"
                                     "Search term,Campaign,Clicks,Impr.,Cost,Conversions\n"
                                     "wholesaling jobs knoxville,Sellers Search,3,40,$14.20,0\n"
                                     "we buy houses knoxville,Sellers Search,9,120,\"$1,210.00\",4\n"
                                     "Total: Search terms,,12,160,\"$1,224.20\",4\n", encoding="utf-8")
    ads_review.FILES = lambda tk, w: [{"name": "terms.csv", "kind": "text", "path": "inbox/C1-1/01-terms.csv", "why": ""}]
    t = task("ads_review", {"days": "30"})
    r = ads_review.run(t)
    check(r.get("ok") and r["posted"] == ["terms.csv"] and any(n["negative"] == "jobs" for n in r["negatives"])
          and "2 search terms" in "\n".join(r["sections"]), "a search terms export posted in the thread is read the same way")
    check(not r.get("micro") and any(s.startswith("Match keys") for s in r.get("steps") or [])
          and not any(s.startswith("Google bidding") for s in r.get("steps") or []),
          "with nothing connected the review leaves the platform steps out and still says the match keys")
    ads_review.FILES = lambda tk, w: []
    r = ads_review.run(task("ads_review", {"days": "7"}))
    check(not r.get("ok") and "post a Google Ads search terms" in r["problem"],
          "with nothing connected and nothing posted the review says what would let it run")
    gads.CLIENT, meta.CLIENT = FakeAds(), FakeGraph()

    # competitor_ads: allowed to spend, then a dry box that reads only the cache
    competitor_ads.SERP, competitor_ads.APIFY = FakeSerp(), apify_items
    os.environ["INBOUND_SPEND_WHEN_DRY"] = "1"
    t = task("competitor_ads", {"competitor": "map"})
    r = competitor_ads.run(t)
    advs = {a["advertiser"] for a in r.get("advertisers") or []}
    check(r.get("ok") and "Example Home Buyers" not in str(competitor_ads.SERP.asked) and "Unrelated Roofing Co" not in advs
          and r["google"] >= 2 and r["meta"] == 2, "the map pack leaves the business itself out and a text search keeps only its advertiser")
    lessons = " ".join(r.get("lessons") or [])
    check("212 days" in lessons and "1 of 2 Meta ads call out the reader's situation" in lessons
          and "never the line" in lessons, "the lessons name the longest runner, the person-situation ads, and learn no line")
    check(store.spent(task_id=t["id"]) > 0, "the searches and the Ad Library read are booked to the task")
    os.environ.pop("INBOUND_SPEND_WHEN_DRY", None)
    competitor_ads.SERP, competitor_ads.APIFY = None, None
    os.environ["SERPAPI_KEY"] = "test-key-no-network"
    t = task("competitor_ads", {"competitor": "sample-offers.example"})
    r = competitor_ads.run(t)
    check(r.get("ok") and r["dry"] and r["ads"] == 0 and any("does not spend" in n for n in r["notes"])
          and "INBOUND_SPEND_WHEN_DRY" in competitor_ads.render(t, r),
          "on a dry box no search is paid for: only the cache is read, and the answer says how to allow it")


# ---------------------------------------------------------------------- the watch, the search terms and their release
def _stages(check, example: dict) -> None:
    from inbound import history
    from . import channels, release
    from .autopilot import ledger, policy, sweep

    pol = policy.parse(playbook("plan"), EMPLOYEES)
    crm = FakeCRM({})
    out = sweep.run("inbound_ads_watch", crm=crm, now=NOW, pol=pol, sources={}, scorer=object())
    probs = out.problems
    check(out.head.startswith("Ads yesterday, Mon Nov 16: Google $70.00 for 0 conversions; Meta $25.00 for 0 leads"),
          "the watch's head is yesterday's spend and results on both platforms")
    want = ["Google disapproved 1 ad in Sellers Search", "Google campaign Brand is switched on but not serving",
            "Google spent $185 in the last 3 days with no conversion", "The Meta token expires in 3 days",
            "reached each person 5.2 times this week", "Meta disapproved ad Ad01", "only 18% of the pace"]
    for w in want:
        check(any(w in p for p in probs), "the watch finds: %s" % w)
    check(not any("Ad03" in p for p in probs), "a disapproved ad someone paused on purpose is not a problem")
    check(all(channels.classify(p, "adswatch") == "finding" for p in probs),
          "every watch finding reads as the team's work, never as breakage")
    lines = out.lines
    check(any(ln.startswith("Google bidding: step 1 of 5, Maximize clicks") for ln in lines),
          "the watch says the Google bidding step the account has earned (step 1 under 15 conversions)")
    check(any(ln.startswith("Meta goal: Leads.") for ln in lines) and any(ln.startswith("Match keys") for ln in lines),
          "the watch says the Meta goal and the share of leads carrying each match key")
    check(any(ln.startswith("AS05 Inherited house") and "pause it" in ln and "(would stage for a person to release)" in ln
              for ln in lines), "a plan run says the micro setup it would pause and stages nothing")
    snaps = history.snapshots("google_ads", "2026-11-01")
    m_snaps = history.snapshots("meta", "2026-11-01")
    check(len(snaps) == 16 and snaps[1]["day"] == "2026-11-02" and snaps[1]["spend"] == 0 and snaps[-1]["spend"] == 70,
          "every day read is kept as a Google snapshot, a day with no spend as zero")
    check(len(m_snaps) == 16 and m_snaps[-2]["leads"] == 1, "the Meta days are kept too, for Nova's weekly report")
    check(ledger.batches() == [], "the watch stages nothing in plan")
    import inbound.gads as gads_mod
    import inbound.meta as meta_mod
    gads_mod.CLIENT, meta_mod.CLIENT = FakeAds(ready=False), FakeGraph(ready=False)
    out = sweep.run("inbound_ads_watch", crm=crm, now=NOW, pol=pol, sources={}, scorer=object())
    check(len(out.problems) == 1 and channels.classify(out.problems[0], "adswatch") == "setup"
          and "GOOGLE_ADS_DEVELOPER_TOKEN" in out.problems[0] and "META_ACCESS_TOKEN" in out.problems[0],
          "with no account connected the watch says once what to set up, read as a setting to make")
    gads_mod.CLIENT, meta_mod.CLIENT = FakeAds(), FakeGraph(days_left=60)

    # search terms: plan, then live, then the release
    out = sweep.run("inbound_search_terms", crm=crm, now=NOW, pol=pol, sources={}, scorer=object())
    check(out.head.startswith("Would stage 2 negative keywords") and out.batch == 0 and ledger.batches() == [],
          "a plan run says which negatives it would stage and stages nothing")
    check(out.tally.get("not staged: would block a keyword the campaign bids on") == 1,
          "a negative that would block the campaign's own keyword is never staged")
    config.MODE = "live"
    live = policy.parse(playbook("live"), EMPLOYEES)
    try:
        out = sweep.run("inbound_search_terms", crm=crm, now=NOW, pol=live, sources={}, scorer=object())
        bid = out.batch
        b = ledger.batch(bid) if bid else {}
        texts = {(it["text"], it["match_type"]) for it in b.get("items") or []}
        check(bid and b["kind"] == "ads_change" and texts == {("houses for sale", "PHRASE"), ("buy a house", "PHRASE")},
              "a live run stages the negatives as batch kind ads_change")
        check("for a person to release" in out.head and sweep.WAITING_RX.search(out.head),
              "the head says it waits for a person to release it")
        again = sweep.run("inbound_search_terms", crm=crm, now=NOW, pol=live, sources={}, scorer=object())
        check(again.batch == 0 and again.tally.get("not staged: already staged in a batch waiting for release") == 2,
              "the next run does not stage what is already waiting")
        dry = release.run(bid, commit=False)
        check(dry.get("dry") and dry["sent"] == 2 and dry["of"] == 2, "a dry release says what it would add")
        ads = gads_mod.CLIENT
        ads.negatives.append({"campaign": {"id": "7"}, "campaignCriterion": {"keyword": {"text": "houses for sale", "matchType": "PHRASE"}}})
        res = release.run(bid, commit=True)
        ops = ads.mutates[-1]["operations"] if ads.mutates else []
        check(res["sent"] == 1 and len(ops) == 1 and ops[0]["create"]["keyword"] == {"text": "buy a house", "matchType": "PHRASE"}
              and ledger.batch(bid)["status"] == "sent", "the release checks again: a negative already on the campaign is held, the rest added")
        check(res["results"] == {"negative(s) added": 1, "held back": 1} and "Batch %d released: 1 of 2 sent" % bid
              in release.task_render({}, {"released": True, "batch": bid, "result": res}), "the release reads well in Slack")
    finally:
        config.MODE = "dry"


# ---------------------------------------------------------------------- KPI adapters
def _kpi(check) -> None:
    from . import kpi_sources
    from .kpi_sources import google_ads as kga, meta_ads as kma, registry as kreg
    check(kreg.problems() == [], "the KPI adapter table loads with the Google Ads and Meta adapters in it")
    since, until = datetime(2026, 11, 14, 5, tzinfo=timezone.utc), datetime(2026, 11, 17, 5, tzinfo=timezone.utc)
    b = kga.ADAPTER.pull({"id": "gads", "settings": {}}, since, until, ("spend",))
    ev = [e for e in b.events if e.source_id == "gads:%s:7" % YDAY]
    check(ev and ev[0].kind == "spend" and ev[0].amount == 70 and ev[0].tool == "googleads" and not ev[0].exact
          and ev[0].at.astimezone(kpi_sources.zone("America/New_York")).hour == 12,
          "Google Ads spend arrives as one spend event a campaign a day, at noon on the business clock")
    b = kma.ADAPTER.pull({"id": "mads", "settings": {"source": "snapshots"}}, since, until, ("spend",))
    check(any(e.source_id == "meta:2026-11-15:c1" and e.amount == 30 for e in b.events) and b.notes,
          "the Meta adapter can read the watch's own snapshots, no request to Meta")
    check(kpi_sources.connect("gads", "google_ads", "google_ads", {"customer_id": "12"}) != [],
          "a customer id that is not ten digits is refused when the connection is made")
    check(kpi_sources.connect("gads", "google_ads", "google_ads", {"customer_id": "123-456-7890"}) == [],
          "a good Google Ads connection is saved")
    got = kpi_sources.collect(since, until, kinds=("spend",), only=["gads"])
    spend = sum(a.amount or 0 for a in got["events"] if a.kind == "spend")
    check(abs(spend - 185.0) < 0.01, "collect() counts Google Ads spend inside the window once (60 + 55 + 70)")
    check(kga.ADAPTER.check({"id": "gads", "settings": {}}) == []
          and kma.ADAPTER.check({"id": "m", "settings": {"ad_account": "act_5550100"}}) == [],
          "both adapters' read-only probes pass with the accounts connected")


def _blocks(check) -> None:
    from .autopilot import policy
    pb = playbook("plan")
    pb["stages"]["inbound_ads_watch"]["pace_hihg"] = 2
    pb["stages"]["inbound_ad_conversions"]["closed_statuses"] = ["closed", "sold"]
    pb["stages"]["inbound_ad_conversions"]["platforms"] = ["google", "tiktok"]
    pb["stages"]["inbound_ad_conversions"]["google_upload"] = "carrier pigeon"
    pb["stages"]["inbound_ad_conversions"]["qualified_statuses"] = ["Hot Lead", "underwrite"]
    pb["stages"]["inbound_conversions_now"]["conversions_stag"] = "inbound_ad_conversions"
    try:
        policy.parse(pb, EMPLOYEES)
        msg = ""
    except policy.PolicyError as exc:
        msg = str(exc)
    check("did you mean pace_high" in msg and "must not hold sold" in msg and "google and meta only" in msg,
          "a typo, sold counted as a closing and an unknown platform each fail the playbook check")
    check("google_upload is data_manager or ads_api" in msg and "a status is one stage" in msg
          and "did you mean conversions_stage" in msg,
          "an unknown upload path, a status in two stages and a typo on the quarter-hourly stage fail the check too")
    policy.parse(playbook("plan"), EMPLOYEES)
    check(True, "the four stage blocks as handed back load cleanly")
