"""Google's Data Manager API: offline conversions for the seller funnel (the qualified lead, the appointment,
the offer, the contract and the closing) sent back to the Google Ads click that started them.

Why this and not the Google Ads API: since 2026-06-15 a new offline conversion setup must use the Data Manager
API, uploads through the Google Ads API from accounts not on Google's allowlist fail, and the old developer
token path ended 2026-09-09 (verified 2026-12-07). Data Manager needs no developer token: the inbound team's
own Google sign-in (inbound.googleapi.Google) with the datamanager scope is the whole credential.

Verified contract (developers.google.com/data-manager, read 2026-12-07):
  POST {BASE}/events:ingest            destinations (at most 10), events (at most 2,000), consent,
                                       validateOnly, encoding HEX (required when userData is sent)
  GET  {BASE}/requestStatus:retrieve   ?requestId=... read 30 minutes or more after the ingest
  * A destination names the ads account (operatingAccount), the manager it is reached through (loginAccount,
    optional) and the conversion action id (productDestinationId; the action must be "Import from clicks").
  * An event carries one click id (gclid, then gbraid, then wbraid), its time in RFC 3339 with an offset, a
    transactionId (the same id again on the same action restates the value), the value and currency, the
    eventSource (WEB, APP, IN_STORE, PHONE, MESSAGE or OTHER) and up to 10 hashed user identifiers.
  * Email is trimmed and lower case, and for gmail.com and googlemail.com every dot and the + part before
    the @ come out. Phone is E.164 (+18655550101). Both are SHA-256 hex.
  * Any invalid event fails the whole request (a 400). Processing is asynchronous: a 200 only means Google
    received it; requestStatus:retrieve says what was used and why the rest was not.
  * A disabled API answers PERMISSION_DENIED with reason SERVICE_DISABLED; a sign-in without the scope
    answers 403. Both are said here in plain words with the fix.
  * No retraction through events:ingest was found on any page, so none is promised.

Integration layer, portable (requests through googleapi only). Nothing here sends on its own: ingest is
called only by a release a person confirmed, or by the conversions stage when its owner turned on
auto_release (agents/autopilot/inbound_ads.py). Tests set CLIENT to a fake; zero network.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

BASE = "https://datamanager.googleapis.com/v1"
SCOPE = "https://www.googleapis.com/auth/datamanager"
MAX_EVENTS = 2000
MAX_DESTINATIONS = 10
MAX_IDENTIFIERS = 10
SOURCES = ("WEB", "APP", "IN_STORE", "PHONE", "MESSAGE", "OTHER")
STATUSES = ("PROCESSING", "SUCCESS", "FAILED", "PARTIAL_SUCCESS")
CHECK_AFTER_MINUTES = 30        # Google asks that requestStatus is read 30 minutes or more after the ingest
STUCK_AFTER_HOURS = 24          # a request still PROCESSING this long is a problem worth saying
CONNECT = "deploy/inbound_google_connect.py"

CLIENT = None          # a fake or a configured Client; tests set it, a release builds one per run

# Each processing reason in plain words. Keys are the short name: the API's own names carry a prefix
# (PROCESSING_ERROR_REASON_, PROCESSING_WARNING_REASON_), which short_reason() takes off.
REASONS = {
    "EXPIRED_CLICK": "the click was more than 90 days before the stage",
    "CLICK_NOT_FOUND": "Google found no click for that id",
    "INVALID_GCLID": "the click id is not one Google recognizes (cut short, or from another account)",
    "INVALID_GBRAID": "the app click id (gbraid) is not one Google recognizes",
    "INVALID_WBRAID": "the web click id (wbraid) is not one Google recognizes",
    "DUPLICATE_GCLID": "that click was already sent for this conversion action",
    "DUPLICATE_TRANSACTION_ID": "this stage was already sent for the lead under the same transaction id",
    "CONVERSION_PRECEDES_CLICK": "the stage time is earlier than the click, so Google cannot credit the ad",
    "TOO_RECENT_CLICK": "the click is too recent for Google to match yet, so it goes up again on a later run",
    "TOO_RECENT_CONVERSION_ACTION": "the conversion action was made in the last few hours; it goes up again later",
    "EVENT_TOO_OLD": "the stage happened too long ago for Google to take it",
    "DENIED_CONSENT": "the person declined ad data use, so Google did not use their details",
    "NO_CONSENT": "no consent was recorded for the person, so Google could not use their details",
    "UNKNOWN_CONSENT": "the person's consent was unknown, so Google could not use their details",
    "INTERNAL_ERROR": "Google had an internal error; it goes up again on a later run",
    "INVALID_EVENT": "the event was not in a form Google accepts",
    "INVALID_FORMAT": "the event was not in a form Google accepts",
    "DESTINATION_ACCOUNT_ENHANCED_CONVERSIONS_TERMS_NOT_SIGNED":
        "the ads account has not accepted the customer data terms (Google Ads, Goals, Settings)",
    "OPERATING_ACCOUNT_MISMATCH_FOR_AD_IDENTIFIER": "the click belongs to a different ads account than the one named",
    "INSUFFICIENT_MATCHED_TRANSACTIONS": "too few of the events matched a click for Google to use them yet",
    "INSUFFICIENT_TRANSACTIONS": "too few events for Google to use them yet",
}
# Reasons that clear on their own: the conversion is tried again on a later run instead of written off.
RETRYABLE = {"TOO_RECENT_CLICK", "TOO_RECENT_CONVERSION_ACTION", "INTERNAL_ERROR", "INSUFFICIENT_MATCHED_TRANSACTIONS",
             "INSUFFICIENT_TRANSACTIONS"}


class DataManagerError(RuntimeError):
    """A call the Data Manager API refused or could not take. The message says why and how to fix it."""

    def __init__(self, message: str, status: int = 0, lines: list | None = None, reason: str = "", fix: str = ""):
        super().__init__(message)
        self.status = status
        self.lines = list(lines or [])
        self.reason = reason
        self.fix = fix


# ---------------------------------------------------------------------- normalizing and hashing
def norm_email(email: str) -> str:
    """Google's rule: trimmed and lower case; for gmail.com and googlemail.com every dot and the + part
    before the @ come out (the name part 'Pat.Sample+ads' at Gmail becomes 'patsample'). '' when not an email."""
    e = re.sub(r"\s+", "", str(email or "")).lower()
    local, sep, domain = e.partition("@")
    if not sep or not local or not domain or "@" in domain or "." not in domain:
        return ""
    if domain in ("gmail.com", "googlemail.com"):
        local = local.split("+", 1)[0].replace(".", "")
        if not local:
            return ""
    return "%s@%s" % (local, domain)


def norm_phone(phone: str) -> str:
    """E.164. A US number becomes '+1' and ten digits; a number already written with a + and another country
    code keeps its digits. '' when it is not a phone number."""
    raw = str(phone or "").strip()
    d = re.sub(r"\D", "", raw)
    if raw.startswith("+") and not d.startswith("1") and 8 <= len(d) <= 15:
        return "+" + d
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    return "+1" + d if len(d) == 10 else ""


def hash_hex(value: str) -> str:
    """SHA-256 as lower-case hex ('' for nothing). Normalize first: norm_email, norm_phone."""
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest() if value else ""


def _is_hex64(v: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{64}", v or ""))


def _hashed(given: str, raw: str, norm) -> str:
    """An identifier already hashed (64 hex characters) is kept; otherwise the raw value is normalized and
    hashed here. Plain text is never sent: a 'hashed' value that is not hex is hashed again from the raw."""
    g = str(given or "").strip().lower()
    if _is_hex64(g):
        return g
    return hash_hex(norm(raw))


def timestamp(when) -> str:
    """RFC 3339 with an offset, in UTC: '2026-12-07T15:04:05+00:00'. A datetime or an ISO string."""
    if isinstance(when, str) and when.strip():
        try:
            when = datetime.fromisoformat(when.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise DataManagerError("a conversion time must read like 2026-12-07T15:04:05+00:00 (got %r)" % when) from exc
    w = when if isinstance(when, datetime) else datetime.now(timezone.utc)
    if w.tzinfo is None:
        w = w.replace(tzinfo=timezone.utc)
    return w.astimezone(timezone.utc).isoformat(timespec="seconds")


def _consent_word(v) -> str:
    w = str(v or "").strip().upper()
    if w in ("GRANTED", "CONSENT_GRANTED", "TRUE", "YES", "1"):
        return "CONSENT_GRANTED"
    if w in ("DENIED", "CONSENT_DENIED", "FALSE", "NO", "0"):
        return "CONSENT_DENIED"
    return ""


def consent_block(consent) -> dict:
    """The person's own answer as Data Manager wants it, or {} when it is not known (never assumed).
    A word ('granted', 'denied', 'GRANTED') fills adUserData; a dict may name adUserData and
    adPersonalization (or ad_user_data and ad_personalization) separately."""
    if isinstance(consent, dict):
        out = {}
        for key, names in (("adUserData", ("adUserData", "ad_user_data")),
                           ("adPersonalization", ("adPersonalization", "ad_personalization"))):
            for n in names:
                w = _consent_word(consent.get(n))
                if w:
                    out[key] = w
                    break
        return out
    w = _consent_word(consent)
    return {"adUserData": w} if w else {}


def _digits_tail(raw) -> str:
    """'123-456-7890' -> '1234567890'; 'customers/1/conversionActions/987' -> '987' (the last segment)."""
    s = str(raw or "").strip()
    if "/" in s:
        s = s.rstrip("/").split("/")[-1]
    return re.sub(r"\D", "", s)


# ---------------------------------------------------------------------- the shapes
def event(*, transaction_id, when, value=None, currency="USD", gclid="", gbraid="", wbraid="", email="", phone="",
          hashed_email="", hashed_phone="", source="WEB", consent="") -> dict:
    """One conversion event. The strongest click id wins (gclid, then gbraid, then wbraid). Email and phone
    go in hashed (they match the lead when there is no click id, and lift the match beside one). consent is
    the person's own answer and is left out when unknown."""
    tid = str(transaction_id or "").strip()
    if not tid:
        raise DataManagerError("every conversion needs a transaction id (the lead and the stage), so a resend restates it")
    src = str(source or "WEB").strip().upper()
    if src in ("CALL", "PHONE_CALL"):
        src = "PHONE"
    if src not in SOURCES:
        src = "OTHER"
    e: dict = {"transactionId": tid[:128], "eventTimestamp": timestamp(when), "eventSource": src}
    if gclid:
        e["adIdentifiers"] = {"gclid": str(gclid).strip()}
    elif gbraid:
        e["adIdentifiers"] = {"gbraid": str(gbraid).strip()}
    elif wbraid:
        e["adIdentifiers"] = {"wbraid": str(wbraid).strip()}
    try:
        v = float(value) if value not in (None, "") else 0.0
    except (TypeError, ValueError):
        v = 0.0
    if v > 0:
        e["conversionValue"] = round(v, 2)
        e["currency"] = (currency or "USD").upper()
    ids = []
    he = _hashed(hashed_email, email, norm_email)
    hp = _hashed(hashed_phone, phone, norm_phone)
    if he:
        ids.append({"emailAddress": he})
    if hp:
        ids.append({"phoneNumber": hp})
    if ids:
        e["userData"] = {"userIdentifiers": ids[:MAX_IDENTIFIERS]}
    c = consent_block(consent)
    if c:
        e["consent"] = c
    return e


def destination(customer_id, conversion_action_id, login_customer_id="") -> dict:
    """Where the events go: the ads account, the conversion action, and the manager account it is reached
    through when there is one."""
    cid = _digits_tail(customer_id) if "customers/" not in str(customer_id or "") else \
        re.sub(r"\D", "", str(customer_id).split("customers/")[1].split("/")[0])
    act = _digits_tail(conversion_action_id)
    if len(cid) != 10:
        raise DataManagerError("the Google Ads account id must be 10 digits (got %r): set ads.google_customer_id" % customer_id)
    if not act:
        raise DataManagerError("no conversion action id: create the action (Goals, Conversions, Import from clicks) "
                               "and put its id in the stage's google_actions")
    d = {"operatingAccount": {"accountType": "GOOGLE_ADS", "accountId": cid}, "productDestinationId": act}
    login = _digits_tail(login_customer_id)
    if login:
        d["loginAccount"] = {"accountType": "GOOGLE_ADS", "accountId": login}
    return d


# ---------------------------------------------------------------------- errors in plain words
SCOPE_FIX = ("re-run %s so the sign-in carries the Data Manager permission (a sign-in made before 2026-12-07 "
             "must be redone for conversions)" % CONNECT)
ENABLE_FIX = ("turn the API on: Google Cloud console, the project behind the sign-in, APIs and services, Library, "
              "Data Manager API, Enable; then wait a few minutes")


def _error(body) -> dict:
    if isinstance(body, list):
        body = body[0] if body else {}
    if not isinstance(body, dict):
        return {}
    return body.get("error") if isinstance(body.get("error"), dict) else body


def reason_of(body) -> str:
    """The machine reason of an error body: SERVICE_DISABLED, ACCESS_TOKEN_SCOPE_INSUFFICIENT,
    RESOURCE_EXHAUSTED, or the status word."""
    err = _error(body)
    for d in err.get("details") or []:
        if isinstance(d, dict) and d.get("reason"):
            return str(d["reason"])
    msg = str(err.get("message") or "").lower()
    if "insufficient authentication scopes" in msg or "insufficient scope" in msg:
        return "ACCESS_TOKEN_SCOPE_INSUFFICIENT"
    if "has not been used in project" in msg or "it is disabled" in msg:
        return "SERVICE_DISABLED"
    return str(err.get("status") or "")


def explain(body) -> list[str]:
    """One plain line per problem in an error body, each with its fix where there is one:
    'events[2].eventTimestamp: must be in the past (INVALID_ARGUMENT)'."""
    err = _error(body)
    if not err:
        return []
    out = []
    reason = reason_of(body)
    status = str(err.get("status") or "")
    if reason == "SERVICE_DISABLED":
        out.append("The Data Manager API is not turned on for the Google sign-in's Cloud project: %s." % ENABLE_FIX)
    elif reason in ("ACCESS_TOKEN_SCOPE_INSUFFICIENT", "INSUFFICIENT_SCOPE") or \
            (status == "PERMISSION_DENIED" and "scope" in str(err.get("message") or "").lower()):
        out.append("The Google sign-in does not carry the Data Manager permission: %s." % SCOPE_FIX)
    elif status == "PERMISSION_DENIED":
        out.append("Google says this sign-in may not send conversions to that ads account (check that the "
                   "signed-in user can reach it, and the manager id when it sits under a manager).")
    elif status == "UNAUTHENTICATED":
        out.append("Google refused the sign-in: re-run %s." % CONNECT)
    elif status == "RESOURCE_EXHAUSTED" or reason == "RATE_LIMIT_EXCEEDED":
        out.append("Google asked us to slow down (too many requests); the next run tries again.")
    for d in err.get("details") or []:
        if not isinstance(d, dict):
            continue
        for v in d.get("fieldViolations") or []:
            if isinstance(v, dict):
                f = v.get("field") or ""
                why = v.get("description") or "not accepted"
                r = v.get("reason") or ""
                out.append("%s%s%s" % ((f + ": ") if f else "", why, (" (%s)" % r) if r else ""))
    if not out:
        msg = str(err.get("message") or "").strip()
        if msg or status:
            out.append("%s%s" % (msg or "Google refused the call", (" (%s)" % status) if status else ""))
    return out


def fix_for(reason: str) -> str:
    if reason == "SERVICE_DISABLED":
        return ENABLE_FIX
    if reason in ("ACCESS_TOKEN_SCOPE_INSUFFICIENT", "INSUFFICIENT_SCOPE"):
        return SCOPE_FIX
    return ""


def short_reason(reason: str) -> str:
    r = str(reason or "").strip().upper()
    for prefix in ("PROCESSING_ERROR_REASON_", "PROCESSING_WARNING_REASON_", "PROCESSING_ERROR_", "PROCESSING_WARNING_"):
        if r.startswith(prefix):
            return r[len(prefix):]
    return r


def plain_reason(reason: str) -> str:
    """A processing reason in plain words; an unknown one is said in its own words, lower case."""
    s = short_reason(reason)
    if s in REASONS:
        return REASONS[s]
    return s.replace("_", " ").lower() or "no reason given"


def retryable(reason: str) -> bool:
    return short_reason(reason) in RETRYABLE


# ---------------------------------------------------------------------- the client
class Client:
    """Data Manager on the inbound team's Google sign-in (INBOUND_GOOGLE_*, datamanager scope). No developer
    token and no login-customer-id header: the destination's loginAccount is the access path."""

    def __init__(self, google=None, base: str = BASE):
        if google is None:
            from . import googleapi
            google = googleapi.Google()
        self.google = google
        self.base = base.rstrip("/")
        self.calls = 0

    def ready(self) -> bool:
        return not self.missing()

    def missing(self) -> list[str]:
        return list(self.google.missing()) if hasattr(self.google, "missing") else []

    def url(self, path: str) -> str:
        return "%s/%s" % (self.base, path.lstrip("/"))

    def call(self, method: str, path: str, body: dict | None = None, params: dict | None = None):
        """One call; the parsed JSON back. A refusal raises DataManagerError in plain words with its fix."""
        if not self.ready():
            raise DataManagerError("Google is not connected for the inbound team (missing: %s): run %s"
                                   % (", ".join(self.missing()), CONNECT))
        self.calls += 1
        kw: dict = {}
        if body is not None:
            kw["json"] = body
        if params:
            kw["params"] = params
        try:
            from . import googleapi
            auth_error = googleapi.GoogleAuthError
        except ImportError:  # pragma: no cover
            auth_error = RuntimeError
        try:
            r = self.google.request(method, self.url(path), headers={"Content-Type": "application/json"}, **kw)
        except auth_error as exc:
            raise DataManagerError(str(exc), reason="UNAUTHENTICATED", fix="re-run %s" % CONNECT) from exc
        except Exception as exc:  # noqa: BLE001  (requests' own errors, a timeout)
            raise DataManagerError("Google's Data Manager could not be reached (%s)" % str(exc)[:160]) from exc
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code >= 400:
            lines = explain(data) or ["HTTP %s: %s" % (r.status_code, (getattr(r, "text", "") or "")[:200])]
            reason = reason_of(data)
            raise DataManagerError("Google's Data Manager refused the call (HTTP %s): %s"
                                   % (r.status_code, "; ".join(lines[:3])), r.status_code, lines, reason, fix_for(reason))
        return data if isinstance(data, dict) else {}


def client(google=None):
    """The configured client: CLIENT when a test or the brain set one, else a new one on the sign-in."""
    return CLIENT if CLIENT is not None else Client(google)


# ---------------------------------------------------------------------- send and check
def _warning_lines(data: dict) -> list[str]:
    out = []
    for w in data.get("fieldWarnings") or data.get("warnings") or []:
        if isinstance(w, dict):
            f = w.get("field") or ""
            out.append("%s%s%s" % ((f + ": ") if f else "", w.get("description") or "warning",
                                   (" (%s)" % w["reason"]) if w.get("reason") else ""))
    return out


def ingest(events, destinations, *, validate_only=False, consent=None, client=None) -> dict:
    """Send events to destinations in one request. Returns {"request_id", "warnings", "sent"}. A 200 means
    received; the request status says later what Google used. validate_only checks without recording."""
    events = list(events or [])
    destinations = list(destinations or [])
    if not events:
        return {"request_id": "", "warnings": [], "sent": 0}
    if len(events) > MAX_EVENTS:
        raise DataManagerError("Google takes at most %d events in one request (got %d)" % (MAX_EVENTS, len(events)))
    if not destinations:
        raise DataManagerError("no destination: name the ads account and the conversion action")
    if len(destinations) > MAX_DESTINATIONS:
        raise DataManagerError("Google takes at most %d destinations in one request" % MAX_DESTINATIONS)
    body: dict = {"destinations": destinations, "events": events, "validateOnly": bool(validate_only)}
    if any(isinstance(e, dict) and e.get("userData") for e in events):
        body["encoding"] = "HEX"
    c = consent_block(consent) if consent is not None else {}
    if c:
        body["consent"] = c
    data = (client or globals()["client"]()).call("POST", "events:ingest", body)
    return {"request_id": str(data.get("requestId") or ""), "warnings": _warning_lines(data), "sent": len(events)}


def _counts(info) -> list[dict]:
    out = []
    if not isinstance(info, dict):
        return out
    for c in info.get("errorCounts") or info.get("warningCounts") or []:
        if not isinstance(c, dict):
            continue
        reason = str(c.get("reason") or "")
        try:
            n = int(c.get("recordCount") or 0)
        except (TypeError, ValueError):
            n = 0
        idx = []
        for i in c.get("recordIndices") or []:
            try:
                idx.append(int(i))
            except (TypeError, ValueError):
                continue
        out.append({"reason": reason, "short": short_reason(reason), "count": n, "indexes": idx,
                    "why": plain_reason(reason), "retry": retryable(reason)})
    return out


def parse_status(data) -> dict:
    """requestStatus:retrieve read into {"status", "per_destination", "errors", "warnings"}. The overall
    status is PROCESSING while any destination is, SUCCESS when all are, FAILED when all failed, else
    PARTIAL_SUCCESS; UNKNOWN when Google gave no destination."""
    rows = []
    errors: list[dict] = []
    warnings: list[dict] = []
    for d in (data or {}).get("requestStatusPerDestination") or []:
        if not isinstance(d, dict):
            continue
        st = str(d.get("requestStatus") or "").upper()
        if st.startswith("REQUEST_STATUS_"):
            st = st[len("REQUEST_STATUS_"):]
        dest = d.get("destination") if isinstance(d.get("destination"), dict) else {}
        try:
            records = int(((d.get("eventsIngestionStatus") or {}).get("recordCount")) or 0)
        except (TypeError, ValueError, AttributeError):
            records = 0
        errs = _counts(d.get("errorInfo"))
        warns = _counts(d.get("warningInfo"))
        errors += errs
        warnings += warns
        rows.append({"status": st or "UNKNOWN", "action": str(dest.get("productDestinationId") or ""),
                     "account": str(((dest.get("operatingAccount") or {}).get("accountId")) or ""),
                     "records": records, "errors": errs, "warnings": warns})
    sts = [r["status"] for r in rows]
    if not sts:
        overall = "UNKNOWN"
    elif "PROCESSING" in sts:
        overall = "PROCESSING"
    elif all(s == "SUCCESS" for s in sts):
        overall = "SUCCESS"
    elif all(s == "FAILED" for s in sts):
        overall = "FAILED"
    else:
        overall = "PARTIAL_SUCCESS"
    return {"status": overall, "per_destination": rows, "errors": errors, "warnings": warnings}


def request_status(request_id, client=None) -> dict:
    """What Google did with an ingest, read 30 minutes or more after it."""
    rid = str(request_id or "").strip()
    if not rid:
        raise DataManagerError("no request id to check")
    data = (client or globals()["client"]()).call("GET", "requestStatus:retrieve", params={"requestId": rid})
    return parse_status(data)


def status_lines(st: dict, limit: int = 6) -> list[str]:
    """A parsed status in plain lines: one per refusal reason with how many conversions it covered."""
    out = []
    for e in (st or {}).get("errors") or []:
        n = e.get("count") or 0
        out.append("%d conversion%s refused: %s" % (n, "" if n == 1 else "s", e.get("why") or "no reason given"))
    for w in (st or {}).get("warnings") or []:
        n = w.get("count") or 0
        out.append("%d conversion%s with a warning: %s" % (n, "" if n == 1 else "s", w.get("why") or "no reason given"))
    return out[:limit]
