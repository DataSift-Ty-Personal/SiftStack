"""Meta (Facebook and Instagram) for the inbound team over the Graph API: spend and leads by campaign, ad
set and ad, ads with their review status, the token's health, a lead ad's answers, the leadgen webhook's
checks, and CRM events sent back through the Conversions API.

Integration layer: it reads the install's own ad account. The writes (send_crm_events, set_adset_budget)
are called only by a release a person confirmed, or by the conversions stage when its owner turned on
auto_release (agents/autopilot/inbound_ads.py); fetch_lead is a read Nova's intake makes when a lead ad's
webhook arrives.

Settings:
  META_ACCESS_TOKEN    a system user token with ads_read and leads_retrieval (and ads_management for the CRM
                       events); a person's own token lapses in about 60 days, a system user's does not
  META_APP_ID, META_APP_SECRET
                       the app's id and secret: debug_token reads the token's expiry with them, every call
                       carries appsecret_proof, and the leadgen webhook's X-Hub-Signature-256 is checked with
                       the secret
  META_VERIFY_TOKEN    the word the leadgen webhook subscription is verified with (hub.verify_token)
  META_GRAPH_VERSION   default v23.0, pinned in one place (the scripts this was learned from ran v20 to v23)
  META_RETRIES, META_MAX_WAIT_S
                       how often and how long a rate-limited call is waited out (3 tries, 60 seconds at most)
  META_LEAD_EVENT_SOURCE
                       the CRM's name in a CRM event's custom_data.lead_event_source (default SiftStack)

Lessons built in:
  * A Conversions API token expired with no alarm and eight weeks of events were lost, so token_health() is
    read every morning, and an error answer is always read, never taken as a quiet success.
  * A refund reused the purchase's event id and Meta's dedupe threw it away: every CRM event carries an id of
    its own, made from the lead and the stage (event_id_for).
  * Only the NAMES of the match keys sent are logged (em+lead_id+ph), never a value.
  * Rate limits (codes 4, 17, 32, 613 and the ads management limits 80000 to 80014) are waited out; a POST is
    sent again only after a throttle, because a throttled request was never processed.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import time
from datetime import datetime, timezone

import requests

log = logging.getLogger(__name__)

GRAPH = "https://graph.facebook.com"
DEFAULT_VERSION = "v23.0"
THROTTLE_CODES = {4, 17, 32, 613} | set(range(80000, 80015))
THROTTLE_SUBCODES = {2446079, 1487742}
TOKEN_CODES = {190, 102}
LEAD_ACTIONS = ("lead",)
LEAD_PARTS = ("onsite_conversion.lead_grouped", "offsite_conversion.fb_pixel_lead")
FLAGGED = {"DISAPPROVED": "disapproved", "WITH_ISSUES": "has issues", "PENDING_BILLING_INFO": "waiting on billing"}
ACCOUNT_STATUS = {1: "active", 2: "disabled", 3: "unsettled (a bill is unpaid)", 7: "in risk review",
                  8: "waiting on a payment", 9: "in a grace period", 100: "closing", 101: "closed"}
LEAD_FIELDS = "id,created_time,field_data,ad_id,adset_id,form_id,campaign_id,custom_disclaimer_responses,is_organic,platform"
INSIGHT_FIELDS = ("campaign_id,campaign_name,adset_id,adset_name,ad_id,ad_name,spend,impressions,reach,clicks,"
                  "inline_link_clicks,inline_link_click_ctr,ctr,frequency,actions,date_start,date_stop")

CLIENT = None          # a fake or a configured Graph client; tests set it
SLEEP = time.sleep     # tests set a no-op


class MetaError(RuntimeError):
    """A call Meta refused or could not take, in plain words, with Meta's code kept."""

    def __init__(self, message: str, code: int | None = None, subcode: int | None = None, fbtrace_id: str = ""):
        super().__init__(message)
        self.code, self.subcode, self.fbtrace_id = code, subcode, fbtrace_id

    @property
    def token_problem(self) -> bool:
        return self.code in TOKEN_CODES


def _setting(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def version() -> str:
    v = _setting("META_GRAPH_VERSION", DEFAULT_VERSION)
    return v if v.startswith("v") else "v" + v


def account_id(raw) -> str:
    """'act_123', whether given '123', 'act_123' or an Ads Manager link."""
    d = re.sub(r"\D", "", str(raw or "").replace("act_", ""))
    return "act_%s" % d if d else ""


def _plain(err: dict, status: int) -> str:
    code, sub = err.get("code"), err.get("error_subcode")
    msg = str(err.get("error_user_msg") or err.get("message") or "no message")[:240]
    if code in TOKEN_CODES:
        return ("the Meta token has expired or was revoked (code %s%s): make a new system user token and set "
                "META_ACCESS_TOKEN" % (code, ("/%s" % sub) if sub else ""))
    if code == 10 or code == 200:
        return "the Meta token lacks a permission this needs (code %s): %s" % (code, msg)
    return "Meta refused the call (HTTP %s, code %s%s): %s" % (status, code, ("/%s" % sub) if sub else "", msg)


class Graph:
    """The Graph API with one token. ready() says whether a token is set; missing() names what is not."""

    def __init__(self, token: str | None = None, *, api_version: str | None = None, session=None,
                 app_id: str | None = None, app_secret: str | None = None, retries: int | None = None,
                 max_wait: float | None = None):
        self.token = token if token is not None else _setting("META_ACCESS_TOKEN")
        self.version = api_version or version()
        self.http = session or requests.Session()
        self.app_id = app_id if app_id is not None else _setting("META_APP_ID")
        self.app_secret = app_secret if app_secret is not None else _setting("META_APP_SECRET")
        self.retries = int(retries if retries is not None else (_setting("META_RETRIES") or 3))
        self.max_wait = float(max_wait if max_wait is not None else (_setting("META_MAX_WAIT_S") or 60))
        self.calls = 0

    def ready(self) -> bool:
        return bool(self.token)

    def missing(self) -> list[str]:
        return [] if self.token else ["META_ACCESS_TOKEN"]

    @staticmethod
    def _clean(d: dict) -> dict:
        return {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in d.items() if v not in (None, "")}

    def _params(self, params: dict, token: str | None = None) -> dict:
        """Query parameters: lists and dicts as JSON, empties out, and appsecret_proof on every call made with
        the install's own token when the app secret is set."""
        p = self._clean(params)
        if self.app_secret and self.token and token is None:
            p["appsecret_proof"] = hmac.new(self.app_secret.encode(), self.token.encode(), hashlib.sha256).hexdigest()
        return p

    def _do(self, method: str, path: str, params: dict | None = None, data: dict | None = None,
            token: str | None = None) -> dict:
        if not (token or self.token):
            raise MetaError("Meta is not connected for the inbound team (set META_ACCESS_TOKEN)")
        url = path if path.startswith("http") else "%s/%s/%s" % (GRAPH, self.version, path.lstrip("/"))
        headers = {} if token else {"Authorization": "Bearer %s" % self.token}
        q = self._params(dict(params or {}), token)
        if "appsecret_proof=" in url:
            q.pop("appsecret_proof", None)          # a paging.next link already carries it
        if token:
            q["access_token"] = token
        body = self._clean(dict(data or {})) if data is not None else None
        for attempt in range(max(1, self.retries)):
            self.calls += 1
            try:
                r = self.http.request(method, url, params=q, data=body, headers=headers, timeout=60)
            except requests.RequestException as exc:
                if method == "GET" and attempt < self.retries - 1:
                    SLEEP(min(self.max_wait, 5 * (attempt + 1)))
                    continue
                raise MetaError("Meta could not be reached (%s)" % str(exc)[:160]) from exc
            try:
                j = r.json()
            except ValueError:
                j = {}
            err = j.get("error") if isinstance(j, dict) else None
            if r.status_code < 400 and not err:
                return j if isinstance(j, dict) else {"data": j}
            err = err if isinstance(err, dict) else {"message": (getattr(r, "text", "") or "")[:200]}
            code, sub = err.get("code"), err.get("error_subcode")
            throttled = code in THROTTLE_CODES or sub in THROTTLE_SUBCODES
            if throttled and attempt < self.retries - 1:
                SLEEP(min(self.max_wait, 30 * (2 ** attempt)))
                continue
            if r.status_code >= 500 and method == "GET" and attempt < self.retries - 1:
                SLEEP(min(self.max_wait, 5 * (attempt + 1)))
                continue
            raise MetaError(_plain(err, r.status_code), code, sub, str(err.get("fbtrace_id") or ""))
        raise MetaError("Meta kept refusing the call")

    def get(self, path: str, **params) -> dict:
        return self._do("GET", path, params)

    def post(self, path: str, data: dict) -> dict:
        return self._do("POST", path, data=data)

    def pages(self, path: str, max_pages: int = 20, **params) -> list[dict]:
        """Every row of a paged answer, following paging.next."""
        out, j = [], self.get(path, **params)
        for _ in range(max_pages):
            out += [x for x in j.get("data") or [] if isinstance(x, dict)]
            nxt = (j.get("paging") or {}).get("next")
            if not nxt:
                break
            j = self._do("GET", nxt)
        return out


def client() -> Graph:
    return CLIENT if CLIENT is not None else Graph()


# ---------------------------------------------------------------------- reading the account
def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def leads_of(actions) -> float:
    """Leads in an insights row: the 'lead' total when Meta gives it, else the on-form and pixel parts."""
    acts = {str(a.get("action_type")): _num(a.get("value")) for a in actions or [] if isinstance(a, dict)}
    for k in LEAD_ACTIONS:
        if k in acts:
            return acts[k]
    return sum(acts.get(k, 0.0) for k in LEAD_PARTS)


def insights(graph: Graph, account: str, start: str, end: str, level: str = "campaign", daily: bool = False) -> list[dict]:
    """Spend, reach and leads for each campaign, ad set or ad (level) between two days, one row a day when daily."""
    if level not in ("account", "campaign", "adset", "ad"):
        raise MetaError("level must be account, campaign, adset or ad")
    rows = graph.pages("%s/insights" % account_id(account), level=level, fields=INSIGHT_FIELDS,
                       time_range={"since": start, "until": end}, time_increment=1 if daily else None, limit=500)
    out = []
    for r in rows:
        spend = round(_num(r.get("spend")), 2)
        leads = leads_of(r.get("actions"))
        out.append({"day": r.get("date_start", "") if daily else "", "start": r.get("date_start", ""), "end": r.get("date_stop", ""),
                    "campaign_id": str(r.get("campaign_id", "")), "campaign": r.get("campaign_name", ""),
                    "adset_id": str(r.get("adset_id", "")), "adset": r.get("adset_name", ""),
                    "ad_id": str(r.get("ad_id", "")), "ad": r.get("ad_name", ""), "spend": spend,
                    "impressions": int(_num(r.get("impressions"))), "reach": int(_num(r.get("reach"))),
                    "clicks": int(_num(r.get("clicks"))), "link_clicks": int(_num(r.get("inline_link_clicks"))),
                    "link_ctr": round(_num(r.get("inline_link_click_ctr")), 2), "ctr": round(_num(r.get("ctr")), 2),
                    "frequency": round(_num(r.get("frequency")), 2), "leads": leads,
                    "cpl": round(spend / leads, 2) if leads else None})
    return out


def totals(rows: list[dict]) -> dict:
    t = {"spend": 0.0, "impressions": 0, "clicks": 0, "link_clicks": 0, "leads": 0.0}
    for r in rows:
        for k in t:
            t[k] += r.get(k) or 0
    t = {k: round(v, 2) if isinstance(v, float) else v for k, v in t.items()}
    t["cpl"] = round(t["spend"] / t["leads"], 2) if t["leads"] else None
    t["link_ctr"] = round(100.0 * t["link_clicks"] / t["impressions"], 2) if t["impressions"] else None
    return t


def by_day(rows: list[dict]) -> dict[str, dict]:
    days: dict[str, list] = {}
    for r in rows:
        days.setdefault(r.get("day") or r.get("start") or "", []).append(r)
    return {d: dict(totals(rs), campaigns=[{"id": r["campaign_id"], "name": r["campaign"], "spend": r["spend"],
                                           "leads": r["leads"]} for r in rs])
            for d, rs in sorted(days.items()) if d}


def ads_status(graph: Graph, account: str) -> list[dict]:
    """Every ad with its delivery status and, when Meta held it back, the review's own words."""
    rows = graph.pages("%s/ads" % account_id(account), limit=200,
                       fields="id,name,effective_status,configured_status,adset_id,campaign_id,ad_review_feedback")
    out = []
    for r in rows:
        fb = r.get("ad_review_feedback") or {}
        reasons = []
        for scope in ("global", "placement_specific"):
            part = fb.get(scope) or {}
            if isinstance(part, dict):
                reasons += ["%s: %s" % (k, v if isinstance(v, str) else json.dumps(v)[:120]) for k, v in part.items()]
        out.append({"ad_id": str(r.get("id", "")), "ad": r.get("name", ""), "effective_status": r.get("effective_status", ""),
                    "configured_status": r.get("configured_status", ""), "adset_id": str(r.get("adset_id", "")),
                    "campaign_id": str(r.get("campaign_id", "")), "feedback": reasons})
    return out


def flagged(rows: list[dict]) -> list[dict]:
    """Ads Meta disapproved or flagged, that someone switched on (an ad paused on purpose is not a problem)."""
    return [r for r in rows if r.get("effective_status") in FLAGGED and r.get("configured_status") != "PAUSED"]


def token_health(graph: Graph) -> dict:
    """Is the token alive, and for how long? With the app's id and secret, debug_token gives the expiry and the
    scopes; without them, a cheap call proves it works today."""
    if not graph.ready():
        return {"ok": False, "why": "META_ACCESS_TOKEN is not set", "expires_at": None, "days_left": None, "scopes": []}
    now = time.time()
    if graph.app_id and graph.app_secret:
        try:
            j = graph._do("GET", "debug_token", {"input_token": graph.token}, token="%s|%s" % (graph.app_id, graph.app_secret))
        except MetaError as exc:
            return {"ok": False, "why": str(exc), "expires_at": None, "days_left": None, "scopes": []}
        d = j.get("data") or {}
        exp = int(d.get("expires_at") or 0)
        left = None if not exp else round((exp - now) / 86400.0, 1)
        ok = bool(d.get("is_valid")) and (left is None or left > 0)
        why = "" if ok else str(((d.get("error") or {}).get("message")) or "the token is no longer valid")
        return {"ok": ok, "why": why, "expires_at": exp or None, "days_left": left, "scopes": list(d.get("scopes") or []),
                "type": d.get("type", "")}
    try:
        graph.get("me", fields="id,name")
    except MetaError as exc:
        return {"ok": False, "why": str(exc), "expires_at": None, "days_left": None, "scopes": []}
    return {"ok": True, "why": "", "expires_at": None, "days_left": None, "scopes": [],
            "note": "set META_APP_ID and META_APP_SECRET to read the expiry date too"}


def account_health(graph: Graph, account: str) -> dict:
    j = graph.get(account_id(account), fields="name,account_status,disable_reason,currency,timezone_name")
    status = int(_num(j.get("account_status")))
    return {"ok": status in (1, 201), "status": ACCOUNT_STATUS.get(status, "status %s" % status), "name": j.get("name", ""),
            "currency": j.get("currency", ""), "timezone": j.get("timezone_name", "")}


# ---------------------------------------------------------------------- lead ads
def fetch_lead(leadgen_id: str, *, graph: Graph | None = None) -> dict:
    """One lead ad's answers, as Meta keeps them: id, created_time, field_data, ad_id, adset_id, form_id,
    campaign_id (and the consent checkboxes the form carried). leadform.normalize(lead, 'meta_lead_ad') reads
    it as it is. Raises MetaError with a plain sentence when it cannot be read (no token, an expired one, a
    lead id this token cannot see)."""
    lid = re.sub(r"\D", "", str(leadgen_id or ""))
    if not lid:
        raise MetaError("no lead id to fetch")
    j = (graph or client()).get(lid, fields=LEAD_FIELDS)
    j = dict(j)
    j.setdefault("id", lid)
    j["leadgen_id"] = lid
    return j


def consent_from_lead(lead: dict, consent_text: str = "") -> dict:
    """The consent a lead ad's checkbox recorded, in leadform's shape: given True when every checkbox the
    form showed was ticked, False when one was not, None when the form had none. The words come from the
    form itself (consent_text), so they can be kept beside the answer."""
    rows = [r for r in (lead or {}).get("custom_disclaimer_responses") or [] if isinstance(r, dict)]
    if not rows:
        return {"given": None, "text": consent_text}
    ticked = all(str(r.get("is_checked")).lower() in ("1", "true", "yes") for r in rows)
    return {"given": ticked, "text": consent_text}


def verify_subscription(params: dict, verify_token: str | None = None) -> tuple[int, str]:
    """The leadgen webhook's subscription check: hub.mode subscribe and hub.verify_token equal to
    META_VERIFY_TOKEN gives (200, hub.challenge); anything else (403, ''). With no META_VERIFY_TOKEN the
    hook's own secret (INBOUND_HOOK_SECRET) is the token, the same rule inbound/hook.verify follows, so
    one secret is enough to set up and the two never disagree."""
    want = verify_token if verify_token is not None else (_setting("META_VERIFY_TOKEN")
                                                          or _setting("INBOUND_HOOK_SECRET"))
    p = params or {}
    if not want or p.get("hub.mode") != "subscribe":
        return 403, ""
    if not hmac.compare_digest(str(p.get("hub.verify_token") or ""), want):
        return 403, ""
    return 200, str(p.get("hub.challenge") or "")


def signature_ok(raw: bytes, header: str, secret: str | None = None) -> bool:
    """X-Hub-Signature-256 ('sha256=<hex>') checked against an HMAC of the raw body with META_APP_SECRET."""
    key = secret if secret is not None else _setting("META_APP_SECRET")
    if not key or not header or not str(header).startswith("sha256="):
        return False
    want = hmac.new(key.encode(), raw or b"", hashlib.sha256).hexdigest()
    return hmac.compare_digest(str(header)[7:].strip().lower(), want)


def leadgen_changes(body: dict) -> list[dict]:
    """The leads a leadgen webhook delivery announces: [{leadgen_id, page_id, form_id, ad_id, adgroup_id,
    created_time}]. Meta sends ids only; fetch_lead reads each one's answers."""
    out = []
    for entry in (body or {}).get("entry") or []:
        for ch in (entry or {}).get("changes") or []:
            if (ch or {}).get("field") != "leadgen":
                continue
            v = ch.get("value") or {}
            if v.get("leadgen_id"):
                out.append({"leadgen_id": str(v.get("leadgen_id")), "page_id": str(v.get("page_id") or entry.get("id") or ""),
                            "form_id": str(v.get("form_id") or ""), "ad_id": str(v.get("ad_id") or ""),
                            "adgroup_id": str(v.get("adgroup_id") or ""), "created_time": v.get("created_time")})
    return out


# ---------------------------------------------------------------------- CRM events (Conversions API)
def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest() if text else ""


def norm_email(email: str) -> str:
    e = (email or "").strip().lower()
    return e if "@" in e else ""


def norm_phone(phone: str) -> str:
    """Digits with the country code and no plus: '18655550101'."""
    d = re.sub(r"\D", "", phone or "")
    if len(d) == 10:
        d = "1" + d
    return d if len(d) == 11 and d.startswith("1") else ""


def norm_name(name: str) -> str:
    return re.sub(r"[^\w]", "", (name or "").strip().lower())


def event_id_for(lead_key: str, stage: str) -> str:
    """One id per lead per stage, so a contract and a closing are two events and a re-send of the same stage
    is one (a refund once reused its purchase's id and Meta's dedupe threw it away)."""
    return "crm_%s_%s" % (re.sub(r"[^a-z0-9]+", "", (stage or "").lower()) or "stage",
                          hashlib.sha256(str(lead_key or "").encode()).hexdigest()[:20])


def norm_city(city: str) -> str:
    """Meta's rule: lower case, letters only, no spaces ('Fountain City' -> 'fountaincity')."""
    return re.sub(r"[^a-z]", "", (city or "").strip().lower())


def norm_state(state: str) -> str:
    """The two-letter code, lower case; anything else is left out rather than sent wrong."""
    s = re.sub(r"[^a-z]", "", (state or "").strip().lower())
    return s if len(s) == 2 else ""


def norm_zip(zip_code: str) -> str:
    """A US ZIP: the first five digits."""
    d = re.sub(r"\D", "", str(zip_code or ""))
    return d[:5] if len(d) >= 5 else ""


def norm_country(country: str) -> str:
    c = re.sub(r"[^a-z]", "", (country or "").strip().lower())
    return c if len(c) == 2 else ""


def user_data(*, lead_id: str = "", email: str = "", phone: str = "", first: str = "", last: str = "",
              external_id: str = "", fbc: str = "", fbp: str = "", city: str = "", state: str = "",
              zip: str = "", country: str = "") -> dict:
    """Meta's user_data: the lead id raw (Meta's own id), fbc and fbp raw (they are Meta's own cookies), and
    every personal value hashed after Meta's normalization (email and phone, first and last name, city, the
    state's two letters, the ZIP's first five digits, the country's two letters, external_id = the
    DataSift record uuid). Empty keys are left out."""
    u: dict = {}
    lid = re.sub(r"\D", "", str(lead_id or ""))
    if lid:
        u["lead_id"] = int(lid)
    for key, val in (("em", sha256(norm_email(email))), ("ph", sha256(norm_phone(phone))),
                     ("fn", sha256(norm_name(first))), ("ln", sha256(norm_name(last))),
                     ("ct", sha256(norm_city(city))), ("st", sha256(norm_state(state))),
                     ("zp", sha256(norm_zip(zip))), ("country", sha256(norm_country(country))),
                     ("external_id", sha256(str(external_id or "").strip().lower()))):
        if val:
            u[key] = [val]
    if fbc:
        u["fbc"] = str(fbc)
    if fbp:
        u["fbp"] = str(fbp)
    return u


def fbc_from(fbclid: str, when: datetime | None) -> str:
    """fb.1.<ms>.<fbclid>, built only from the lead's own click id and its own time (never a stale one)."""
    if not fbclid:
        return ""
    w = when or datetime.now(timezone.utc)
    return "fb.1.%d.%s" % (int(w.timestamp() * 1000), fbclid)


def lead_event_source() -> str:
    """The CRM's name Meta reads in custom_data.lead_event_source: META_LEAD_EVENT_SOURCE, else SiftStack."""
    return _setting("META_LEAD_EVENT_SOURCE") or "SiftStack"


def crm_event(event_name: str, when: datetime | None, user: dict, *, event_id: str, value: float | None = None,
              currency: str = "USD") -> dict:
    """One CRM event: action_source system_generated, custom_data event_source crm and lead_event_source the
    CRM's name (META_LEAD_EVENT_SOURCE, default SiftStack), as the Conversions API's lead integration reads them."""
    w = when or datetime.now(timezone.utc)
    if w.tzinfo is None:
        w = w.replace(tzinfo=timezone.utc)
    custom = {"event_source": "crm", "lead_event_source": lead_event_source()}
    if value:
        custom.update(value=round(float(value), 2), currency=currency or "USD")
    return {"event_name": event_name, "event_time": int(w.timestamp()), "action_source": "system_generated",
            "event_id": event_id, "user_data": dict(user or {}), "custom_data": custom}


def website_event(event_name: str, when: datetime | None, user: dict, *, event_id: str, event_source_url: str,
                  client_ip: str = "", client_user_agent: str = "", value: float | None = None,
                  currency: str = "USD") -> dict:
    """One website event sent server-side (the Lead a person sent from the site's form): action_source
    website, the page's URL, the browser's IP and user agent unhashed (Meta needs the user agent and the URL
    for a website event), and the page's own event_id so a browser Lead with the same id is deduped."""
    w = when or datetime.now(timezone.utc)
    if w.tzinfo is None:
        w = w.replace(tzinfo=timezone.utc)
    u = dict(user or {})
    if client_ip:
        u["client_ip_address"] = str(client_ip)
    if client_user_agent:
        u["client_user_agent"] = str(client_user_agent)
    ev = {"event_name": event_name, "event_time": int(w.timestamp()), "action_source": "website",
          "event_id": str(event_id or ""), "event_source_url": str(event_source_url or ""), "user_data": u}
    if value:
        ev["custom_data"] = {"value": round(float(value), 2), "currency": currency or "USD"}
    return ev


def match_keys(event: dict) -> str:
    """The names of the match keys an event carries, for the log: never a value."""
    return "+".join(sorted((event.get("user_data") or {}).keys())) or "none"


def send_crm_events(dataset_id: str, events: list[dict], *, graph: Graph | None = None,
                    test_event_code: str = "") -> dict:
    """Send CRM events to a dataset (the pixel's id). Logs only the match key names. Returns
    {sent, received, match_keys, fbtrace_id, messages}; a refusal raises MetaError."""
    ds = re.sub(r"\D", "", str(dataset_id or ""))
    if not ds:
        raise MetaError("no Meta dataset id to send the events to (the pixel id, ads.meta_pixel_id)")
    if not events:
        return {"sent": 0, "received": 0, "match_keys": [], "fbtrace_id": "", "messages": []}
    keys = [match_keys(e) for e in events]
    data = {"data": json.dumps(events, separators=(",", ":"))}
    if test_event_code:
        data["test_event_code"] = test_event_code
    j = (graph or client()).post("%s/events" % ds, data)
    log.info("meta CRM events to dataset %s: %d sent, %s received, keys %s", ds, len(events), j.get("events_received"),
             ", ".join(sorted(set(keys))))
    return {"sent": len(events), "received": int(_num(j.get("events_received"))), "match_keys": keys,
            "fbtrace_id": str(j.get("fbtrace_id") or ""), "messages": list(j.get("messages") or [])}


# ---------------------------------------------------------------------- ad set budgets (a release only)
ADSET_FIELDS = "id,name,status,effective_status,daily_budget,lifetime_budget,start_time,updated_time,created_time,campaign_id"


def _adset_row(j: dict) -> dict:
    cents = _num(j.get("daily_budget"))
    return {"id": str(j.get("id") or ""), "name": str(j.get("name") or ""), "status": str(j.get("status") or ""),
            "effective_status": str(j.get("effective_status") or ""), "campaign_id": str(j.get("campaign_id") or ""),
            "daily": round(cents / 100.0, 2) if cents else 0.0, "lifetime_budget": round(_num(j.get("lifetime_budget")) / 100.0, 2),
            "start_time": str(j.get("start_time") or ""), "updated_time": str(j.get("updated_time") or ""),
            "created_time": str(j.get("created_time") or "")}


def adsets(graph: Graph, account: str) -> list[dict]:
    """Every ad set in the account with its daily budget in dollars (Meta stores cents), status and times."""
    rows = graph.pages("%s/adsets" % account_id(account), fields=ADSET_FIELDS, limit=200)
    return [_adset_row(r) for r in rows]


def get_adset(adset_id: str, *, graph: Graph | None = None) -> dict:
    """One ad set read fresh: the release re-reads it before changing the budget."""
    aid = re.sub(r"\D", "", str(adset_id or ""))
    if not aid:
        raise MetaError("no ad set id")
    return _adset_row((graph or client()).get(aid, fields=ADSET_FIELDS))


def set_adset_budget(adset_id: str, daily_dollars: float, *, graph: Graph | None = None) -> dict:
    """Set an ad set's daily budget in dollars (sent as cents, Meta's unit); 0 or less pauses the ad set.
    Called only by a release a person confirmed. Returns the ad set read back."""
    aid = re.sub(r"\D", "", str(adset_id or ""))
    if not aid:
        raise MetaError("no ad set id")
    g = graph or client()
    d = _num(daily_dollars)
    if d <= 0:
        g.post(aid, {"status": "PAUSED"})
    else:
        g.post(aid, {"daily_budget": int(round(d * 100))})
    return get_adset(aid, graph=g)


def summary_line(t: dict) -> str:
    cpl = (" at $%.0f a lead" % t["cpl"]) if t.get("cpl") else ""
    return "$%s, %s lead%s%s" % ("{:,.2f}".format(t.get("spend") or 0), "%g" % (t.get("leads") or 0),
                                 "" if (t.get("leads") or 0) == 1 else "s", cpl)
